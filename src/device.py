"""Pocket-side installation and bounded, explicit recording controls."""

import argparse
import contextlib
import fcntl
import getpass
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import privacy
from core import APP, ROOT, atom, check, init

UNITS = Path.home() / ".config" / "systemd" / "user"
PREFIX = "everrec24-"
DEVICE = Path.home() / ".local" / "share" / "everrec24"
DEFAULT_SOURCE = "alsa_input.platform-70c0000.ipb-hda.HiFi__hw_HDA__source"


def system(*args, capture=False):
    return subprocess.run(
        ["systemctl", "--user", *args], timeout=45, check=True, capture_output=capture, text=True
    )


def units():
    files = {}
    for name, entry in [
        ("input", "live.py input"),
        ("panel", "panel.py"),
        ("processor", "live.py processor"),
        ("expiry", "privacy.py expire"),
    ]:
        kind = "Type=oneshot" if name == "expiry" else "Restart=on-failure\nRestartSec=4"
        files[PREFIX + name + ".service"] = f"""[Unit]
Description=EverRec 24 {name}
After=basic.target
[Service]
WorkingDirectory=%h/.local/share/everrec24
ExecStart=/usr/bin/python3 -IBu %h/.local/share/everrec24/{entry}
UMask=0077
NoNewPrivileges=yes
KillMode=control-group
LimitCORE=0
Environment=OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
StandardOutput=null
{kind}
"""
    files[privacy.TIMER] = """[Unit]
Description=EverRec 24 approved audio retention
[Timer]
OnCalendar=*-*-* *:00/15:00
Persistent=true
AccuracySec=30s
Unit=everrec24-expiry.service
[Install]
WantedBy=timers.target
"""
    return files


def platform_ready():
    check(
        sys.platform == "linux"
        and os.uname().machine == "aarch64"
        and sys.version_info[:2] == (3, 11),
        "Pocket needs Linux ARM64 with system Python 3.11",
    )
    for name in ("systemctl", "systemd-inhibit", "ffmpeg", "pactl", "ionice", "nice", "timeout"):
        check(shutil.which(name), "Missing " + name)
    import gi

    gi.require_version("Gtk", "3.0")
    import numpy
    from gi.repository import Gtk

    check(Gtk.MAJOR_VERSION == 3 and bool(numpy.__version__), "Requires GTK3 and NumPy")
    system("show", "--property=Version", capture=True)
    check(
        shutil.disk_usage(APP).free > 20 * 2**30,
        "Keep more than 20 GiB free on the Pocket home volume",
    )
    check(
        ROOT.parent == APP and APP.resolve() == DEVICE and os.getuid() != 0,
        "Use the Pocket desktop user",
    )
    check(APP.stat().st_mode & 0o077 == 0, "Private install directory required")


def install():
    platform_ready()
    import setup_vendor

    check(not ROOT.exists(), "Existing data directory. Refusing to initialize.")
    check(
        all(not os.path.lexists(UNITS / name) for name in units()),
        "Existing EverRec units. No overwrite.",
    )
    # Evaluate the pinned runtime with zeroes, never with a connected microphone.
    print(json.dumps(setup_vendor.install(APP)))
    sources = subprocess.check_output(["pactl", "list", "short", "sources"], text=True, timeout=6)
    check(
        DEFAULT_SOURCE in [r.split()[1] for r in sources.splitlines() if len(r.split()) > 1],
        "Pocket built-in source unavailable. Check your model and login session.",
    )
    atom(APP / "source-name", DEFAULT_SOURCE)
    with contextlib.closing(init()):
        state = ROOT / "live"
        state.mkdir(mode=0o700)
        atom(state / "paused.json", {"time": time.time()})
        atom(state / "input.json", {"time": time.time(), "phase": "paused"})
        atom(privacy.CONFIG, privacy.revision(0, privacy.DEFAULT, {}))
        atom(APP / ".privacy-required", "enabled")
    UNITS.mkdir(parents=True, exist_ok=True)
    created = []
    try:
        for name, data in units().items():
            path = UNITS / name
            with path.open("x") as stream:
                created.append(path)
                stream.write(data)
        system("daemon-reload")
        atom(APP / ".identity", "everrec-24-v1")
    except BaseException:
        for path in created:
            with contextlib.suppress(OSError):
                path.unlink()
        raise
    print("Installed with the microphone off. No recording window or model key has been created.")


def key():
    check(sys.stdin.isatty(), "Use an interactive terminal")
    folder = Path.home() / ".config" / "everrec24"
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    check(
        not folder.is_symlink()
        and folder.stat().st_uid == os.getuid()
        and folder.stat().st_mode & 0o077 == 0,
        "Use a private configuration directory",
    )
    value = getpass.getpass("Tiiny API key (hidden, stored only on Pocket): ").strip()
    check(value and value.isascii() and not any(c.isspace() for c in value), "Invalid key")
    atom(folder / "token", value)
    print("Saved on Pocket. Run check to verify local models.")


def doctor():
    platform_ready()
    import inference
    import setup_vendor

    setup_vendor.verify(APP)
    models = inference.request("/api/v1/models/npu/status", timeout=10)["models"]
    active = {m.get("model_id") for m in models if m.get("status") == "running"}
    for model in sorted(inference.LOCAL_MODELS):
        print(model, "ready" if model in active else "unavailable")
    check(
        {inference.ASR, inference.LLM} <= active,
        "Start transcription and summary models in TiinyOS",
    )
    env = system("show-environment", capture=True).stdout.splitlines()
    check(
        any(s.startswith(("DISPLAY=", "WAYLAND_DISPLAY=")) for s in env),
        "Log in to the Pocket desktop so the recording indicator can appear.",
    )
    print("Runtime and required local models are available. The microphone was not opened.")


def authorize(minutes, consent):
    import live

    check(
        consent and type(minutes) is int and 1 <= minutes <= 1440,
        "Obtain consent and choose a window of 1 to 1440 minutes",
    )
    check(privacy.permitted() > 10, "Outside the approved recording schedule")
    doctor()
    with (live.STATE / "button.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        mode, remaining = live.window()
        check(
            mode in ("paused", "expired") and remaining <= 0,
            "An existing window is still active. Use pause or resume.",
        )
        atom(live.PAUSED, {"time": time.time()})
        now = time.time()
        end = now + 60 * minutes
        atom(
            live.PLAN,
            dict(
                start=now,
                end=end,
                boot=live.boot(),
                limit_boot=live.uptime() + 60 * minutes,
                until_local=live.stamp(end),
            ),
        )
        live.EXPIRED.unlink(missing_ok=True)
    system("start", *[PREFIX + part + ".service" for part in ("processor", "panel", "input")])
    for _ in range(50):
        if (
            live.peek("input").get("time", 0) >= now
            and live.peek("input").get("phase") == "paused"
            and live.fresh(live.peek("display"))
        ):
            break
        time.sleep(0.2)
    else:
        raise RuntimeError("No fresh panel or input signal. Recording remains paused.")
    resume(consent)


def resume(consent):
    import live

    check(consent, "Confirm consent first")
    check(
        live.window()[0] == "paused" and live.window()[1] > 3, "No resumable window. Check status."
    )
    check(privacy.permitted() > 3, "Outside the approved schedule")
    system(
        "start", PREFIX + "input.service", PREFIX + "processor.service", PREFIX + "panel.service"
    )
    try:
        live.control("resume")
        for _ in range(60):
            inp = live.peek("input")
            if live.fresh(inp) and inp.get("phase") in ("recording", "listening") and live.panel():
                print("Microphone ON. Automatic detection until", live.peek("lease")["until_local"])
                return
            time.sleep(0.2)
        raise RuntimeError(
            "Could not confirm visible, active detection. Check the desktop and input."
        )
    except BaseException:
        live.control("pause")
        raise


def pause():
    import live

    live.control("pause")
    for _ in range(60):
        if live.window()[0] != "armed" and live.peek("input").get("phase") in (
            "closed",
            "expired",
            "paused",
        ):
            print("Microphone off. No automatic renewal.")
            return
        time.sleep(0.2)
    raise RuntimeError("Pause not confirmed. Check the Pocket panel now.")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command", choices=["install", "status", "key", "check", "start", "pause", "resume"]
    )
    parser.add_argument("--consent", action="store_true")
    parser.add_argument("--minutes", type=int)
    args = parser.parse_args()
    if args.command == "install":
        return install()
    check(
        APP == DEVICE and (APP / ".identity").read_text().strip() == "everrec-24-v1",
        "Wrong installation",
    )
    if args.command == "start":
        return authorize(args.minutes, args.consent)
    if args.command == "resume":
        return resume(args.consent)
    if args.command == "status":
        import live

        print(json.dumps(live.snapshot(), indent=2))
        return
    return {"check": doctor, "key": key, "pause": pause}[args.command]()


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, ImportError) as err:
        sys.exit(f"Pocket check failed: {err}")
