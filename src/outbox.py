"""Serve only the allowed projection, rechecking the bound meeting and current policy under a read lock."""

import hashlib
import io
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import json

import privacy
from bundles import SETS
from core import ARTIFACTS, AUDIO, JOB, check, init, read, sha


def data(x):
    return (json.dumps(x, ensure_ascii=False, indent=2) + "\n").encode()


def prepare(row, policy):
    key = row["id"]
    check(JOB.fullmatch(key), "id")
    d = AUDIO / key
    check(not d.is_symlink() and not (d / "manifest.json").is_symlink(), "directory")
    mode = privacy.share(d, policy)
    if mode == "device":
        return None, None
    if mode == "full" and (privacy.due(row, d, time.time()) or (d / ".expiry.json").exists()):
        mode = "text"
    check(sha(d / "manifest.json") == row["manifest"], "manifest")
    h = read(d / "manifest.json")
    check(set(h) == set(ARTIFACTS), "artifact_set")
    payload = {}
    for k in SETS[mode]:
        f = d / k
        check(f.is_file() and not f.is_symlink(), "non_regular")
        if mode != "full" and k in ("capture.json", "minutes.md"):
            check(sha(f) == h[k], "modified")
            if k == "capture.json":
                meta = read(f)
                payload[k] = data(
                    {
                        name: meta[name]
                        for name in ("id", "seconds", "created", "start_epoch")
                        if name in meta
                    }
                )
            else:
                link = "[Transcript](transcript.txt)" if mode == "text" else ""
                payload[k] = (
                    f.read_text()
                    .replace("[Audio](meeting.wav) · [Transcript](transcript.txt)", link)
                    .encode()
                )
        else:
            payload[k] = f
    digests = {
        k: (hashlib.sha256(v).hexdigest() if isinstance(v, bytes) else h[k])
        for k, v in payload.items()
    }
    manifest = (d / "manifest.json").read_bytes() if mode == "full" else data(digests)
    payload = {"manifest.json": manifest, **payload}
    sizes = {k: (len(v) if isinstance(v, bytes) else v.stat().st_size) for k, v in payload.items()}
    return dict(
        key=key, manifest=hashlib.sha256(manifest).hexdigest(), mode=mode, sizes=sizes
    ), payload


def main(action):
    db = init()
    with privacy.fence():
        policy = privacy.current()
        if action == "list":
            items = []
            for row in db.execute(
                "SELECT id,manifest,done FROM meetings WHERE state='ready' ORDER BY frame"
            ):
                desc, _ = prepare(row, policy)
                if desc:
                    items.append(desc)
            print(json.dumps(items))
            return
        request = json.loads(sys.stdin.buffer.read(8192))
        check(JOB.fullmatch(request["key"]), "bad_key")
        row = db.execute(
            "SELECT id,manifest,done FROM meetings WHERE id=? AND state='ready'", (request["key"],)
        ).fetchone()
        check(row is not None, "not_pending")
        desc, files = prepare(row, policy)
        check(desc and desc["manifest"] == request["manifest"], "policy_changed")
        if action == "fetch":
            check(set(request["offsets"]) == set(files), "file_scope")
            for name, n in desc["sizes"].items():
                offset = request["offsets"][name]
                check(type(offset) is int and 0 <= offset <= n, "offset")
                if n == offset:
                    continue
                value = files[name]
                with io.BytesIO(value) if isinstance(value, bytes) else value.open("rb") as f:
                    f.seek(offset)
                    shutil.copyfileobj(f, sys.stdout.buffer, 65536)
        elif action == "ack":
            with db:
                db.execute(
                    "UPDATE meetings SET state='delivered',acked=COALESCE(acked,?) WHERE id=? AND state='ready' AND manifest=?",
                    (time.time(), row["id"], row["manifest"]),
                )
            print(json.dumps(dict(ok=True)))
        else:
            raise ValueError("unknown action")


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except BrokenPipeError:
        os._exit(1)
    except Exception:
        os._exit(2)
