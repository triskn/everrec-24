"""Managed one-window Pocket input and control. All deadlines are inherited and non-renewable."""

import contextlib
import datetime as dt
import os
import selectors
import shutil
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fcntl
import json
import sqlite3

import privacy
from core import AUDIO, JOB, ROOT, atom, check, init, lock, read
from source import SRC, source_ready

STATE = ROOT / "live"
STATE.mkdir(parents=True, mode=0o700, exist_ok=True)
PLAN = STATE / "lease.json"
PAUSED = STATE / "paused.json"
EXPIRED = STATE / "expired.json"


def peek(k):
    try:
        return read(STATE / (k + ".json"))
    except (ValueError, FileNotFoundError):
        return {}


def stamp(t):
    return dt.datetime.fromtimestamp(t).astimezone().isoformat(timespec="milliseconds")


def uptime():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def boot():
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def event(name, **kw):
    with open(STATE / "activity.jsonl", "a") as f:
        f.write(json.dumps(dict(at=time.time(), event=name, **kw)) + "\n")


def window():
    w = peek("lease")
    if not w:
        return "paused", 0
    if EXPIRED.exists():
        return "expired", 0
    t = time.time()
    if not 0 < w["end"] - w["start"] <= 86400 or t < w["start"] - 1:
        return "fault", 0
    left = w["end"] - t
    if boot() != w["boot"]:
        return "expired", 0
    left = min(left, w["limit_boot"] - uptime())
    if left <= 0:
        return "expired", 0
    if PAUSED.exists() or (STATE / "upgrading").exists():
        return "paused", left
    budget = privacy.permitted(t)
    if budget < 0.8:
        return "limited", 0
    return "armed", min(left, budget)


def fresh(x, seconds=6):
    return abs(time.time() - x.get("time", 0)) < seconds


def panel():
    o = peek("display")
    return fresh(o, 5) and o.get("mode") == "armed" and o.get("visible")


def control(op):
    with (STATE / "button.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        mode, left = window()
        if op == "pause" and mode in ("armed", "limited", "fault"):
            atom(PAUSED, dict(time=time.time()))
            event("paused")
        elif (
            op == "resume"
            and mode == "paused"
            and left > 3
            and privacy.permitted() > 3
            and not (STATE / "upgrading").exists()
        ):
            cur = peek("input")
            check(fresh(cur, 6) and cur["phase"] in ("closed", "paused"), "not_paused")
            PAUSED.unlink()
            event("resumed")
        elif op == "expire" and mode == "expired" and not EXPIRED.exists():
            atom(EXPIRED, dict(time=time.time()))
            event("expired")


def mark(phase, **extra):
    atom(STATE / "input.json", dict(time=time.time(), pid=os.getpid(), phase=phase, **extra))


def snapshot():
    mode, left = window()
    plan = peek("lease")
    inp = peek("input")
    p = peek("display")
    db = sqlite3.connect("file:" + str(ROOT / "meetings.sqlite") + "?mode=ro", uri=True, timeout=4)
    states = dict(
        db.execute("select state,count(*) from meetings where length(input)=32 group by state")
    )
    # Only queue entries that can actually leave the device count as pending sync.
    shareable = 0
    if states.get("ready"):
        policy = privacy.current()
        shareable = sum(
            privacy.share(AUDIO / r[0], policy) != "device"
            for r in db.execute("select id from meetings where state='ready' and length(input)=32")
            if JOB.fullmatch(r[0])
        )
    db.close()
    return dict(
        program="EverRec 24",
        as_of=stamp(time.time()),
        epoch=time.time(),
        window=mode,
        remaining_seconds=round(left, 1),
        end=plan.get("end"),
        until=plan.get("until_local"),
        start=plan.get("start"),
        switch=plan.get("switch"),
        recorder=inp,
        age_s=round(time.time() - inp["time"], 2) if inp else None,
        visible=bool(fresh(p) and p.get("visible")),
        live_saved=sum(states.values()),
        pending_processing=sum(v for k, v in states.items() if k not in ("ready", "delivered")),
        pending_sync=shareable,
        local_only=states.get("ready", 0) - shareable,
        privacy_limited=privacy.permitted() < 3,
        delivered=states.get("delivered", 0),
        retries=peek("processor").get("errors", 0),
        free_gib=round(shutil.disk_usage(ROOT).free / 2**30, 1),
    )


def cleanup(proc):
    if proc is not None and proc.poll() is None:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(1.1)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(2)


def capture(db):
    import listen

    for _ in range(32):
        if window()[0] != "armed":
            return
        if panel():
            break
        time.sleep(0.1)
    check(panel(), "panel")
    source_ready()
    check(shutil.disk_usage(ROOT).free > 20 * 2**30, "space")
    gate = listen.Split(db, uuid.uuid4().hex, "pipe")
    mode, left = window()
    if mode != "armed" or left < 3 or not panel():
        return
    mark("warming")
    mic = stay = None
    origin = time.time()
    last = ""
    reason = "interrupted"
    base = None
    try:
        stay = subprocess.Popen(
            [
                "systemd-inhibit",
                "--what=idle",
                "--who=EverRec 24",
                "--mode=block",
                "--why=Timed meeting window",
                "/usr/bin/sleep",
                str(int(left)),
            ],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
        )
        mode, left = window()
        if mode != "armed" or left < 3 or not panel():
            return
        mic = subprocess.Popen(
            [
                "timeout",
                "--signal=TERM",
                "--kill-after=1",
                f"{left - 0.4:.3f}s",
                "ffmpeg",
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "pulse",
                "-name",
                "EverRec 24",
                "-stream_name",
                "Meeting detection - pause on Pocket",
                "-sample_rate",
                "48000",
                "-channels",
                "2",
                "-i",
                SRC,
                "-af",
                "pan=mono|c0=0.5*c0+0.5*c1,highpass=f=75:p=2",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-f",
                "s16le",
                "pipe:1",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            bufsize=0,
            start_new_session=True,
        )
        event("mic_start", child=mic.pid)
        block = bytearray()
        with selectors.DefaultSelector() as s:
            s.register(mic.stdout, selectors.EVENT_READ)
            warm = 44
            while True:
                mode, left = window()
                if mode != "armed" or left < 0.75:
                    reason = mode if mode != "armed" else "deadline"
                    break
                if not panel():
                    if window()[0] == "paused":
                        reason = "paused"
                        break
                    raise RuntimeError("missing_panel")
                if not s.select(min(1.45, left)):
                    raise TimeoutError("no_audio")
                raw = os.read(mic.stdout.fileno(), listen.N - len(block))
                if not raw:
                    if window()[1] < 2:
                        reason = "deadline"
                        break
                    raise RuntimeError("ffmpeg_closed")
                block.extend(raw)
                if len(block) < listen.N:
                    continue
                raw = bytes(block)
                block.clear()
                if warm:
                    warm -= 1
                    continue
                if base is None:
                    base = time.time()
                    gate.epoch = base
                    event("vad_ready")
                if window()[0] != "armed":
                    reason = "control"
                    break
                gate.accept(raw)
                phase = "recording" if gate.active else "listening"
                if phase != last or gate.i % 62 == 0:
                    if time.time() - base - gate.i * 0.032 > 8:
                        raise TimeoutError("delayed")
                    mark(
                        phase,
                        started=base,
                        frames=gate.i,
                        sampled_s=round(gate.i * 0.032, 3),
                        voice_s=round(gate.voiced * 0.032, 2) if gate.active else 0,
                    )
                    if phase != last:
                        event(phase)
                    last = phase
    finally:
        cleanup(mic)
        if mic:
            mic.stdout.close()
        cleanup(stay)
        mark("closed")
        event("mic_stop", reason=reason, frames=gate.i, elapsed=round(time.time() - origin, 3))
        if gate.active:
            gate.finish("control_stop")


def service():
    from listen import recover

    def stop(*args):
        raise SystemExit

    signal.signal(signal.SIGTERM, stop)
    db = init()
    with lock("input"):
        # A restart must not resume capture left over from a crash.
        control("pause")
        recover(db)
        while True:
            mode, left = window()
            if mode == "expired":
                control("expire")
                mark("expired")
                time.sleep(2)
                continue
            if mode == "limited":
                control("pause")
                mark("paused")
                continue
            if mode == "armed" and left >= 3:
                try:
                    capture(db)
                except Exception as e:
                    code = str(e) if type(e) in (ValueError, RuntimeError) else type(e).__name__
                    event("input_error", code=code[:55])
                    mark("fault", error=code[:55])
                    control("pause")
                    time.sleep(4)
                    recover(db)
            else:
                mark("closed" if mode == "armed" else mode)
                time.sleep(0.7 if mode == "armed" else 1.5)


def process():
    db = init()
    from worker import run

    while True:
        jobs = list(db.execute("select id from meetings where state not in ('ready','delivered')"))
        errors = 0
        if jobs:
            try:
                if run(False):
                    errors = 1
                with contextlib.suppress(BlockingIOError):
                    if privacy.sweep()["errors"]:
                        errors = 1
            except Exception as exc:
                event("processing_error", kind=type(exc).__name__)
                errors = 1
        atom(STATE / "processor.json", dict(time=time.time(), errors=errors))
        time.sleep(15 if errors else 3)


def cli(op):
    if op == "input":
        return service()
    if op == "processor":
        return process()
    if op in ("pause", "resume", "expire"):
        control(op)
        for _ in range(45):
            m = peek("input")
            if op == "resume" and m.get("phase") in ("listening", "recording") and fresh(m):
                break
            if op != "resume" and m.get("phase") in ("paused", "closed", "expired"):
                break
            if window()[0] in ("expired", "inactive") and op != "expire":
                break
            time.sleep(0.2)
        if op == "expire" and window()[0] == "expired" and peek("input").get("phase") != "expired":
            subprocess.run(["systemctl", "--user", "stop", "everrec24-input.service"], timeout=20)
            mark("expired")
    elif op != "status":
        raise ValueError("unsupported operation")
    print(json.dumps(snapshot(), ensure_ascii=False))


if __name__ == "__main__":
    cli(sys.argv[1])
