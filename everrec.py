#!/usr/bin/env python3
"""Build the Mac companion and set up one Pocket. Uses the Python standard library."""

import argparse
import hashlib
import io
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.request import urlopen

BASE = Path(__file__).resolve().parent
SRC = BASE / "src"
sys.path.insert(0, str(SRC))
import ship
from core import atom, check

VERSION = "0.1.0"
BUILD = BASE / "build"
CACHE = BUILD / "packages"
MAC = BUILD / "EverRec 24.app"
APP = Path.home() / "Applications" / "EverRec 24.app"
LABEL = "local.everrec24.pull"
PLIST = Path.home() / "Library" / "LaunchAgents" / (LABEL + ".plist")
DOMAIN = "gui/" + str(os.getuid())
PY = "/usr/bin/python3"
SHARED = "core.py privacy.py brief.py bundles.py".split()
DESKTOP = SHARED + "ship.py sync.py studio.py retrieval_demo.json".split()
POCKET = (
    SHARED
    + (
        "setup_vendor.py worker.py listen.py minutes.py inference.py live.py source.py "
        "voice_groups.py note_checks.py "
        "panel.py outbox.py vault.py boundaries.py memory_index.py semantic.py support.py device.py "
        "lock.json Silero-LICENSE"
    ).split()
)


def assets(offline=False):
    """Download only the two published wheels and verify before reading either one."""
    config = json.loads((SRC / "lock.json").read_bytes())
    CACHE.mkdir(mode=0o700, exist_ok=True, parents=True)
    files = {}
    for project, entry in config.items():
        name = entry["name"]
        check(
            Path(name).name == name and entry["url"].startswith("https://files.pythonhosted.org/"),
            "Bad package source",
        )
        stored = CACHE / name
        if stored.exists():
            raw = stored.read_bytes()
        else:
            check(
                not offline,
                f"Missing {name} in build/packages. Run prepare on a connected Mac first.",
            )
            print("Getting", name)
            with urlopen(entry["url"], timeout=75) as response:
                raw = response.read(32 * 1024**2)
        check(hashlib.sha256(raw).hexdigest() == entry["sha256"], f"Checksum mismatch for {name}")
        if not stored.exists():
            atom(stored, raw)
        if project == "silero":
            with zipfile.ZipFile(io.BytesIO(raw)) as wheel:
                model = wheel.read("silero_vad/data/silero_vad.onnx")
                check(
                    hashlib.sha256(model).hexdigest() == entry["model_sha256"],
                    "Invalid voice model",
                )
                check(
                    wheel.read("silero_vad-6.2.0.dist-info/licenses/LICENSE")
                    == (SRC / "Silero-LICENSE").read_bytes(),
                    "Missing Silero notice",
                )
                files["silero_vad.onnx"] = model
        else:
            files[name] = raw
    return files


def payload(offline=False):
    data = assets(offline)
    for name in POCKET:
        data[name] = (SRC / name).read_bytes()
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, raw in sorted(data.items()):
            archive.writestr(name, raw)
    return result.getvalue()


# stdin contains a fixed archive of program files only. Never merge into an existing installation.
BOOTSTRAP = r"""
import hashlib,io,os,sys,tempfile,zipfile,subprocess
from pathlib import Path
os.umask(0o077)
base=Path.home()/'.local'/'share'
dest=base/'everrec24'
if sys.version_info[:2]!=(3,11) or sys.platform!='linux' or os.uname().machine!='aarch64':
    sys.exit('Expected Pocket Linux ARM64 with system Python 3.11')
if os.getuid()==0 or os.path.lexists(dest):
    sys.exit('Use the desktop account. An existing Pocket installation will never be overwritten.')
raw=sys.stdin.buffer.read(32*1024**2)
if hashlib.sha256(raw).hexdigest()!=sys.argv[1]:
    sys.exit('Transfer incomplete')
base.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(dir=base,prefix='.everrec-install-') as scratch:
    path=Path(scratch)/'payload'
    path.mkdir()
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for name in archive.namelist():
            if not name or Path(name).name!=name or name in ('.','..'):
                sys.exit('Bad archive entry')
            with (path/name).open('xb') as f:
                f.write(archive.read(name))
    if os.path.lexists(dest):
        sys.exit('Pocket installation already exists')
    path.rename(dest)
    try:
        subprocess.run(['/usr/bin/python3','-IB','device.py','install'],cwd=dest,check=True)
    except BaseException:
        if not (dest/'.identity').exists():
            dest.rename(path)
        raise
"""


def build():
    check(sys.platform == "darwin", "Building the companion requires macOS")
    BUILD.mkdir(parents=True, exist_ok=True)
    if MAC.exists():
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(MAC)], check=True)
        expected = app_files()
        resources = MAC / "Contents/Resources"
        check(
            all((resources / k).read_bytes() == b for k, b in expected.items())
            and (resources / "source.sha256").read_text() == build_id(),
            "Move the previous build aside to rebuild",
        )
        return MAC
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        target = Path(work) / MAC.name
        main = target / "Contents/MacOS"
        resources = target / "Contents/Resources"
        main.mkdir(parents=True)
        resources.mkdir()
        info = dict(
            CFBundleName="EverRec 24",
            CFBundleExecutable="EverRec24",
            CFBundleIdentifier="local.everrec24.studio",
            CFBundleVersion="1",
            CFBundleShortVersionString=VERSION,
            CFBundlePackageType="APPL",
            LSMinimumSystemVersion="13.0",
            NSHighResolutionCapable=True,
            NSPrincipalClass="NSApplication",
        )
        (target / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
        for file, raw in app_files().items():
            (resources / file).write_bytes(raw)
        (resources / "source.sha256").write_text(build_id())
        subprocess.run(
            [
                "/usr/bin/xcrun",
                "swiftc",
                "-O",
                "-module-cache-path",
                str(BUILD / "swift-cache"),
                str(SRC / "Studio.swift"),
                "-o",
                str(main / "EverRec24"),
            ],
            check=True,
        )
        subprocess.run(
            ["/usr/bin/codesign", "-s", "-", "--timestamp=none", str(target)], check=True
        )
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(target)], check=True)
        target.rename(MAC)
    return MAC


def app_files():
    files = {k: (SRC / k).read_bytes() for k in DESKTOP}
    html = (BASE / "demo.html").read_text()
    check(html.count('"standalone":true') == 1, "Cannot identify demo mode")
    files["studio.html"] = html.replace('"standalone":true', '"standalone":false').encode()
    return files


def build_id():
    return hashlib.sha256((SRC / "Studio.swift").read_bytes()).hexdigest()


def setup(alias, offline=False):
    import shlex

    ssh = ship.connection(alias)
    check(not ship.paired(), "A Pocket is already paired. Use status to check it.")
    check(not os.path.lexists(APP), "Move the existing ~/Applications/EverRec 24.app aside first.")
    ship.private_home()
    build()
    blob = payload(offline)
    command = shlex.join([PY, "-IB", "-c", BOOTSTRAP, hashlib.sha256(blob).hexdigest()])
    subprocess.run([*ssh, command], input=blob, timeout=180, check=True)
    pair(alias)
    print("Next: python3 everrec.py key")


def pair(alias):
    # Also usable after a partial setup. Never silently reassign an existing receiver.
    check(ship.paired() in (None, alias), "Already paired to a different Pocket.")
    check(not os.path.lexists(APP), "Mac app already exists. Move it aside first.")
    source = build()
    ship.private_home()
    command = (
        "cd " + ship.ROOT + " && " + ship.IDENTITY + " && /usr/bin/python3 -IB device.py status"
    )
    result = json.loads(subprocess.check_output([*ship.connection(alias), command], timeout=20))
    check(result["program"] == "EverRec 24", "Unexpected device response")
    atom(ship.HOST, alias)
    APP.parent.mkdir(exist_ok=True)
    shutil.copytree(source, APP)
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(APP)], check=True)
    print("Paired.", APP)


def mac_sync(action):
    check(APP.is_dir() and ship.paired(), "Pair a Pocket first.")
    command = [PY, "-IB", str(APP / "Contents/Resources/sync.py")]
    if action in ("now", "verify"):
        if action == "verify":
            command.append("--verify")
        subprocess.run(command, check=True)
        return
    settings = dict(
        Label=LABEL,
        ProgramArguments=command,
        RunAtLoad=True,
        StartInterval=45,
        Umask=0o077,
        StandardOutPath="/dev/null",
        StandardErrorPath="/dev/null",
    )
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(PLIST):
        check(
            not PLIST.is_symlink() and plistlib.loads(PLIST.read_bytes()) == settings,
            "A different launch agent exists at this path.",
        )
    target = DOMAIN + "/" + LABEL
    active = (
        subprocess.run(
            ["/bin/launchctl", "print", target],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
        == 0
    )
    check(not active or PLIST.is_file(), "Unknown existing launch agent")
    if action == "on":
        if not active:
            atom(PLIST, plistlib.dumps(settings))
            subprocess.run(["/bin/launchctl", "bootstrap", DOMAIN, str(PLIST)], check=True)
        print("Mac pull enabled at login and every 45 seconds.")
    else:
        if active:
            subprocess.run(["/bin/launchctl", "bootout", target], check=True)
        PLIST.unlink(missing_ok=True)
        print("Automatic pull disabled. Existing files kept.")


def remote(args):
    import shlex

    cmd = [PY, "-IB", "device.py", args.command]
    if args.command in ("start", "resume"):
        check(args.consent, "Only proceed with everyone's permission. Then include --consent.")
        cmd.append("--consent")
        if args.command == "start":
            check(1 <= args.minutes <= 1440, "Choose a duration of 1 to 1440 minutes")
            cmd.extend(["--minutes", str(args.minutes)])
    tty = args.command == "key"
    command = "cd " + ship.ROOT + " && " + ship.IDENTITY + " && exec " + shlex.join(cmd)
    subprocess.run([*ship.connect(tty), command], check=True, timeout=None if tty else 90)


def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser(
        description="EverRec 24 · Local meeting notes for Pocket and Mac"
    )
    parser.add_argument("--version", action="version", version=f"EverRec 24 {VERSION}")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="Show the path to the standalone sample library")
    commands.add_parser("build", help="Build the Mac app without contacting Pocket")
    commands.add_parser(
        "prepare", help="Download and verify two pinned voice packages on this computer"
    )
    for name in ("setup", "pair"):
        sub = commands.add_parser(
            name,
            help="Install on a new Pocket"
            if name == "setup"
            else "Attach a previously set up Pocket",
        )
        sub.add_argument("alias", help="Verified OpenSSH host alias")
        if name == "setup":
            sub.add_argument(
                "--offline", action="store_true", help="Only read packages from build/packages"
            )
    for name, description in [
        ("key", "Enter the device key in a private SSH prompt"),
        ("check", "Check dependencies and local models"),
        ("status", "Read device status"),
        ("pause", "Stop microphone capture"),
        ("resume", "Continue an unexpired window"),
        ("start", "Open a new, limited recording window"),
    ]:
        sub = commands.add_parser(name, help=description)
        if name == "start":
            sub.add_argument("minutes", type=int)
        if name in ("start", "resume"):
            sub.add_argument(
                "--consent", action="store_true", help="Everyone present has agreed to recording"
            )
    commands.add_parser("sync", help="Pull notes or manage automatic pull").add_argument(
        "mode", choices=("now", "verify", "on", "off"), nargs="?", default="now"
    )
    args = parser.parse_args(argv)
    if args.command == "demo":
        print((BASE / "demo.html").as_uri())
    elif args.command == "build":
        print(build())
    elif args.command == "prepare":
        assets()
        print("Voice packages verified in", CACHE)
    elif args.command == "setup":
        setup(args.alias, args.offline)
    elif args.command == "pair":
        pair(args.alias)
    elif args.command == "sync":
        mac_sync(args.mode)
    else:
        remote(args)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as e:
        if isinstance(e, subprocess.SubprocessError):
            sys.exit("Command failed. Check the message above and see docs/setup.md.")
        sys.exit(str(e))
