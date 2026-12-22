"""Mac pull with a bounded SSH request, resumable verified chunks and idempotent acknowledgements."""

import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bundles import contents
from core import ARTIFACTS, JOB, atom, check, read, sha
from ship import IDENTITY, connect
from ship import ROOT as REMOTE

HERE = Path(__file__).resolve().parent
DEST = Path.home() / "EverRec 24" / "Meetings"
ORDER = ("manifest.json",) + ARTIFACTS


def command(action):
    check(action in ("list", "fetch", "ack"), "action")
    return [
        *connect(),
        "cd "
        + REMOTE
        + " && "
        + IDENTITY
        + " && umask 077 && nice -n 18 ionice -c3 python3 -IB outbox.py "
        + action,
    ]


def rpc(action, info=None):
    return json.loads(
        subprocess.check_output(command(action), input=json.dumps(info or {}).encode(), timeout=25)
    )


def verify(folder, desc):
    order = contents(desc)
    check(folder.is_dir() and not folder.is_symlink(), "folder")
    for name in order:
        p = folder / name
        check(
            not p.is_symlink() and p.is_file() and p.stat().st_size == desc["sizes"][name], "size"
        )
    check(sha(folder / "manifest.json") == desc["manifest"], "manifest_hash")
    h = read(folder / "manifest.json")
    check(set(h) == set(order[1:]), "expected_set")
    for name, expected in h.items():
        check(sha(folder / name) == expected, "digest_" + name)
    check(read(folder / "capture.json")["id"] == desc["key"], "id_mismatch")


def receive(d, cut=None):
    order = contents(d)
    key = d["key"]
    sizes = d["sizes"]
    check(JOB.fullmatch(key) and re.fullmatch("[0-9a-f]{64}", d["manifest"]), "invalid_job")
    check(
        set(sizes) == set(order)
        and all(type(n) is int and 0 < n <= 536870912 for n in sizes.values())
        and sizes["manifest.json"] <= 8192,
        "oversize",
    )
    dest = DEST / key
    if dest.exists():
        verify(dest, d)
        return dict(key=key, existing=True, resumed=0, received=0)
    tmp = DEST / (".part-" + key + "-" + d["manifest"][:16])
    tmp.mkdir(mode=0o700, exist_ok=True)
    check(not tmp.is_symlink() and tmp.stat().st_uid == os.getuid(), "invalid staging")
    offsets = {}
    for name in order:
        p = tmp / name
        check(not p.is_symlink() and (not p.exists() or p.is_file()), "unsafe file")
        offsets[name] = p.stat().st_size if p.exists() else 0
        check(offsets[name] <= sizes[name], "invalid offset")
    total = sum(offsets.values())
    received = 0
    if total < sum(sizes.values()):
        with subprocess.Popen(
            command("fetch"),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as proc:
            alarm = threading.Timer(600, proc.kill)
            alarm.start()
            try:
                proc.stdin.write(
                    json.dumps(dict(key=key, manifest=d["manifest"], offsets=offsets)).encode()
                )
                proc.stdin.close()
                for name in order:
                    remain = sizes[name] - offsets[name]
                    with (tmp / name).open("ab") as f:
                        while remain > 0:
                            n = min(65536, remain)
                            if cut is not None:
                                n = min(n, cut - received)
                            if n <= 0:
                                f.flush()
                                os.fsync(f.fileno())
                                raise InterruptedError("interruption_test")
                            b = proc.stdout.read(n)
                            if not b:
                                raise ConnectionError("short_stream")
                            f.write(b)
                            received += len(b)
                            remain -= len(b)
                        f.flush()
                        os.fsync(f.fileno())
                check(not proc.stdout.read(1) and proc.wait() == 0, "ssh_incomplete")
            finally:
                alarm.cancel()
                if proc.poll() is None:
                    proc.kill()
    try:
        verify(tmp, d)
    except ValueError:
        tmp.rename(tmp.with_name(".rejected-" + key + "-" + str(time.time_ns())))
        raise
    atom(tmp / "receipt.json", dict(**d, verified_at=time.time(), bytes=sum(sizes.values())))
    tmp.rename(dest)
    fd = os.open(DEST, os.O_RDONLY)
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)
    verify(dest, d)
    return dict(key=key, existing=False, resumed=total, received=received)


def poll(no_ack=False):
    pending = rpc("list")
    results = []
    for d in pending:
        r = receive(d)
        if not no_ack:
            check(rpc("ack", dict(key=d["key"], manifest=d["manifest"]))["ok"], "ack")
        results.append(r)
    return results


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--watch", action="store_true")
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    DEST.parent.mkdir(mode=0o700, exist_ok=True)
    check(
        not DEST.parent.is_symlink() and DEST.parent.stat().st_uid == os.getuid(), "unsafe_parent"
    )
    DEST.mkdir(mode=0o700, exist_ok=True)
    check(
        not DEST.is_symlink()
        and DEST.stat().st_uid == os.getuid()
        and not DEST.stat().st_mode & 0o077,
        "unsafe_root",
    )
    with (DEST / ".sync.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            try:
                result = [] if args.verify else poll()
                items = [
                    d
                    for d in DEST.iterdir()
                    if JOB.fullmatch(d.name) and d.is_dir() and not d.is_symlink()
                ]
                if args.verify:
                    for d in items:
                        verify(d, read(d / "receipt.json"))
                print(
                    json.dumps(
                        {"accepted": len(result), "local": len(items), "verified": args.verify}
                    ),
                    flush=True,
                )
            except (ConnectionError, subprocess.SubprocessError, OSError, ValueError) as exc:
                if not args.watch:
                    raise
                print("Retrying after", type(exc).__name__, flush=True)
            if not args.watch:
                break
            time.sleep(45)


if __name__ == "__main__":
    main()
