"""EverRec 24. Enforce permission at the source, before any bytes are exported."""

import contextlib
import datetime as dt
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fcntl
import hashlib
import json
import os
import re
import time

from core import APP, AUDIO, JOB, ROOT, atom, check, init, read, sha

TZ = None  # fromtimestamp uses the device time zone
CONFIG = ROOT / "privacy.json"
PAUSE = ROOT / "live" / "paused.json"
LEVELS = ("device", "notes", "text", "full")
DEFAULT = dict(
    share="notes", days=-1, kb="off", auto=False, period="any", start="09:00", end="18:00"
)
TIMER = "everrec24-expiry.timer"


def clockval(value):
    check(type(value) == str and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value), "time")
    return int(value[:2]) * 3600 + int(value[3:]) * 60


def rules(t):
    check(type(t) == dict and set(t) == set(DEFAULT), "fields")
    check(
        t["share"] in LEVELS and t["kb"] in ("off", "notes", "text") and type(t["auto"]) == bool,
        "level",
    )
    check(
        t["period"] in ("any", "daily", "weekday")
        and type(t["days"]) == int
        and t["days"] in (-1, 0, 1, 7, 30),
        "days",
    )
    a, b = clockval(t["start"]), clockval(t["end"])
    check(t["period"] == "any" or a < b, "range")
    check(t["kb"] != "off" or not t["auto"], "disabled")
    check(t["kb"] == "off" or LEVELS.index(t["kb"]) <= LEVELS.index(t["share"]), "scope")
    check(t["days"] != 0 or t["share"] != "full", "audio_conflict")
    return t


def fingerprint(v):
    return hashlib.sha256(json.dumps(v, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def revision(seq, prefs, choices):
    doc = dict(version=seq, settings=rules(prefs), choices=choices)
    return dict(doc, sha=fingerprint(doc))


def current():
    if not os.path.lexists(CONFIG):
        check(not (APP / ".privacy-required").exists(), "missing_settings")
        return revision(0, DEFAULT, {})
    check(not CONFIG.is_symlink(), "policy_link")
    r = read(CONFIG)
    check(r == revision(r["version"], r["settings"], r["choices"]), "policy_changed")
    return r


@contextlib.contextmanager
def fence(exclusive=False):
    with (ROOT / "privacy.lock").open("a") as fd:
        fcntl.flock(fd, (fcntl.LOCK_EX | fcntl.LOCK_NB) if exclusive else fcntl.LOCK_SH)
        yield


def remaining(prefs, now):
    if prefs["period"] == "any":
        return 86401
    stamp = dt.datetime.fromtimestamp(now, TZ)
    if prefs["period"] == "weekday" and stamp.weekday() > 4:
        return 0
    second = stamp.hour * 3600 + stamp.minute * 60 + stamp.second + stamp.microsecond / 1e6
    start, end = clockval(prefs["start"]), clockval(prefs["end"])
    return max(0, end - second) if second >= start else 0


def permitted(now=None):
    try:
        return remaining(current()["settings"], time.time() if now is None else now)
    except Exception:
        return 0


def seal(d):
    check(JOB.fullmatch(d.name) and d.parent == AUDIO and not d.is_symlink(), "folder")
    p = d / ".privacy.json"
    if p.exists():
        return pinned(d)
    r = current()
    fields = dict(id=d.name, version=r["version"], settings=r["settings"], stamp=time.time())
    atom(p, dict(fields, sha=fingerprint(fields)))
    return fields


def pinned(d):
    p = d / ".privacy.json"
    if not os.path.lexists(p):
        return None
    check(not d.is_symlink() and not p.is_symlink(), "link")
    v = read(p)
    h = v.pop("sha")
    check(v["id"] == d.name and fingerprint(v) == h and rules(v["settings"]), "bad_pin")
    return v


def level(mode):
    return LEVELS.index(mode) if mode != "off" else 0


def missing_pin(d, stamp):
    if stamp is not None:
        return False
    marker = APP / ".privacy-required"
    return marker.is_file() and (d / "capture.json").stat().st_mtime >= marker.stat().st_mtime


def share(d, policy):
    stamp = pinned(d)
    if missing_pin(d, stamp):
        return "device"
    original = stamp["settings"]["share"] if stamp else "notes"
    return LEVELS[min(level(original), level(policy["settings"]["share"]))]


def access(d, policy):
    cfg = policy["settings"]
    stamp = pinned(d)
    # A legacy record can only be explicitly selected. It is never enrolled by an automatic rule.
    if missing_pin(d, stamp):
        return "off", "off"
    maximum = min(level(cfg["kb"]), level(cfg["share"]))
    if stamp:
        maximum = min(maximum, level(stamp["settings"]["share"]))
    chosen = policy["choices"].get(d.name)
    if chosen is None and stamp and stamp["settings"]["auto"]:
        chosen = stamp["settings"]["kb"]
    effective = min(maximum, level(chosen or "off"))
    return (LEVELS[effective] if effective else "off"), (LEVELS[maximum] if maximum else "off")


def due(row, d, now):
    stamp = pinned(d)
    if not stamp or stamp["version"] < 1 or stamp["settings"]["days"] < 0:
        return False
    return (
        row["done"] is not None
        and row["done"] >= stamp["stamp"]
        and now >= row["done"] + stamp["settings"]["days"] * 86400
    )


def sweep(now=None):
    # Only future, explicitly stamped, finalized in-room meetings. No transcript or historical cleanup.
    now = time.time() if now is None else now
    n = bad = 0
    with fence(True), contextlib.closing(init()) as db:
        for row in db.execute(
            "SELECT id,done,manifest,digest FROM meetings WHERE length(input)=32 AND state IN ('ready','delivered')"
        ):
            try:
                key = row["id"]
                check(JOB.fullmatch(key), "id")
                d = AUDIO / key
                wav = d / "meeting.wav"
                if not due(row, d, now) or not wav.exists():
                    continue
                check(
                    not d.is_symlink()
                    and not wav.is_symlink()
                    and wav.is_file()
                    and wav.stat().st_nlink == 1,
                    "link",
                )
                check(
                    sha(d / "manifest.json") == row["manifest"]
                    and read(d / "manifest.json")["meeting.wav"] == row["digest"],
                    "original",
                )
                cap = read(d / "capture.json")
                check(
                    cap.get("mode") == "pipe"
                    and cap["id"] == key
                    and sha(wav) == row["digest"] == cap["sha256"],
                    "audio",
                )
                atom(d / ".expiry.json", dict(expired=now, policy=pinned(d)["version"]))
                wav.unlink()
                n += 1
            except Exception:
                bad += 1
        atom(ROOT / "expiry-status.json", dict(at=now, removed=n, errors=bad))
    return dict(removed=n, errors=bad)


def timer():
    cmd = ["systemctl", "--user"]
    subprocess.run([*cmd, "enable", "--now", TIMER], timeout=12, check=True, capture_output=True)
    subprocess.run(
        [*cmd, "is-active", "--quiet", TIMER], timeout=5, check=True, capture_output=True
    )


def listrows(db):
    return db.execute(
        "SELECT id,created,samples,done,state,manifest FROM meetings WHERE length(input)=32 AND state IN ('ready','delivered') ORDER BY created DESC,id DESC"
    )


def catalog(db, policy):
    result = []
    for r in listrows(db):
        if not JOB.fullmatch(r["id"]):
            continue
        d = AUDIO / r["id"]
        if d.is_symlink() or not d.is_dir():
            continue
        effective, maximum = access(d, policy)
        stamp = pinned(d)
        expiration = None
        if stamp and stamp["settings"]["days"] >= 0 and r["done"]:
            expiration = r["done"] + stamp["settings"]["days"] * 86400
        result.append(
            dict(
                id=d.name,
                at=round(r["created"] - r["samples"] / 16000),
                seconds=round(r["samples"] / 16000),
                access=effective,
                maximum=maximum,
                legacy=not stamp,
                audio=(d / "meeting.wav").is_file(),
                expires=expiration,
            )
        )
    return result


def status(db, r, offset=0):
    data = catalog(db, r)
    check(type(offset) == int and offset >= 0, "offset")
    phase = ROOT / "live" / "input.json"
    inp = read(phase) if phase.exists() else {}
    paused = PAUSE.exists() and inp.get("phase") in ("paused", "closed", "expired")
    s = ROOT / "expiry-status.json"
    return dict(
        version=r["version"],
        sha=r["sha"],
        settings=r["settings"],
        total=len(data),
        selected=sum(x["access"] != "off" for x in data),
        page=data[offset : offset + 40],
        offset=offset,
        paused=paused,
        limited=permitted() < 3,
        expiry=read(s) if s.is_file() else None,
        now=time.time(),
    )


def modify(db, q, arm=timer):
    with fence(True), (ROOT / "live" / "button.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        r = current()
        if q["base"] != r["sha"]:
            return dict(error="conflict")
        cfg = r["settings"]
        choices = dict(r["choices"])
        if q["op"] == "privacy_apply":
            if not (PAUSE.exists() or (ROOT / "live" / "expired.json").exists()):
                return dict(error="pause_first")
            cfg = rules(q["settings"])
            check(q["draft"] == fingerprint(cfg), "draft")
            if cfg["days"] >= 0:
                arm()
        else:
            check(q["op"] == "enroll", "op")
            target = next((x for x in catalog(db, r) if x["id"] == q["id"]), None)
            check(
                target
                and q["scope"] in ("off", "notes", "text")
                and level(q["scope"]) <= level(target["maximum"]),
                "scope",
            )
            choices[target["id"]] = q["scope"]
        r = revision(r["version"] + 1, cfg, choices)
        import boundaries

        boundaries.reconcile(db, r)
        atom(CONFIG, r)
        check(current() == r, "write")
        if os.path.lexists(ROOT / "meeting-memory.sqlite"):
            import memory_index

            memory_index.permission_changed(db, r)
        return status(db, r, q.get("offset", 0))


if __name__ == "__main__":
    if sys.argv[1:] != ["expire"]:
        raise SystemExit(2)
    try:
        result = sweep()
    except BlockingIOError:
        raise SystemExit(0)
    raise SystemExit(int(bool(result["errors"])))
