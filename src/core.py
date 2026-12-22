"""EverRec 24. Private on-device storage and integrity primitives."""

import contextlib
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from pathlib import Path

os.umask(0o077)
APP = Path(__file__).resolve().parent
ROOT = APP / "store"
AUDIO = ROOT / "meetings"
JOB = re.compile(r"m[0-9a-f]{16}-[0-9]{10,15}")
ARTIFACTS = (
    "meeting.wav",
    "capture.json",
    "transcript.json",
    "transcript.txt",
    "minutes.json",
    "minutes.md",
    "timing.json",
)


def check(condition, code):
    if not condition:
        raise ValueError(code)


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for data in iter(lambda: f.read(1 << 19), b""):
            h.update(data)
    return h.hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def atom(path, data):
    if not isinstance(data, bytes):
        data = (
            (data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=2))
            + "\n"
        ).encode()
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".write-", delete=False) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def init():
    for p in (ROOT, AUDIO):
        p.mkdir(exist_ok=True, mode=0o700)
        check(not p.is_symlink() and p.stat().st_uid == os.getuid(), "unsafe_store")
    db = sqlite3.connect(ROOT / "meetings.sqlite", timeout=5)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=FULL")
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS meetings(
       id TEXT PRIMARY KEY, input TEXT NOT NULL, frame INTEGER NOT NULL, samples INTEGER NOT NULL,
       digest TEXT NOT NULL, state TEXT NOT NULL, created REAL NOT NULL, done REAL,
       summary TEXT, last_error TEXT, attempts INTEGER DEFAULT 0, manifest TEXT, acked REAL,
       UNIQUE(input,frame));
    CREATE TABLE IF NOT EXISTS calls(
       id TEXT, stage TEXT, part INTEGER, elapsed REAL, receipt TEXT,
       PRIMARY KEY(id,stage,part));
    """)
    return db


@contextlib.contextmanager
def lock(name):
    with (ROOT / (name + ".lock")).open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def add(db, d):
    cap = read(d / "capture.json")
    check(
        JOB.fullmatch(d.name) and cap["id"] == d.name and sha(d / "meeting.wav") == cap["sha256"],
        "corrupt_audio",
    )
    with db:
        db.execute(
            """INSERT OR IGNORE INTO meetings(id,input,frame,samples,digest,state,created)
          VALUES(?,?,?,?,?,'queued',?)""",
            (
                d.name,
                cap["source"],
                cap["start_sample"],
                cap["samples"],
                cap["sha256"],
                cap["created"],
            ),
        )
        row = db.execute("SELECT digest FROM meetings WHERE id=?", (d.name,)).fetchone()
        check(row and row[0] == cap["sha256"], "audio_conflict")


def clock(t):
    s = max(0, int(t))
    return f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}"
