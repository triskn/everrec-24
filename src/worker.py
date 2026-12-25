"""Restartable SQLite jobs. A successful inference is durable before the next inference starts."""

import argparse
import resource
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import json
import time

import inference as ai
from core import AUDIO, atom, check, clock, init, lock, read, sha

MAX_BLOCK = 150 * 16000


def status(db, key, value):
    with db:
        db.execute("UPDATE meetings SET state=?,last_error=NULL WHERE id=?", (value, key))


def call(db, d, stage, part, func):
    path = d / f".{stage}-{part:03d}.json"
    if not path.is_file():
        value = func()
        atom(path, value)
    else:
        value = read(path)
    receipt = value["stats"]
    with db:
        db.execute(
            "INSERT OR IGNORE INTO calls VALUES(?,?,?,?,?)",
            (d.name, stage, part, receipt["elapsed_s"], json.dumps(receipt)),
        )
    return value


def transcribe(db, d):
    path = d / "meeting.wav"
    cap = read(d / "capture.json")
    check(sha(path) == cap["sha256"], "input_hash")
    status(db, d.name, "transcribing")
    import voice_groups

    voices = voice_groups.Session()
    chunks = []
    rows = []
    display = []
    with wave.open(str(path), "rb") as f:
        n = f.getnframes()
        check(f.getparams()[:3] == (1, 2, 16000) and n == cap["samples"], "wav")
        # For long jobs prefer a pause near the end of each block.
        pos = 0
        while pos < n:
            count = min(MAX_BLOCK, n - pos)
            f.setpos(pos)
            raw = f.readframes(count)
            if pos + count < n:
                import audioop

                low = min(
                    range(count - 10 * 16000, count - 3201, 1600),
                    key=lambda k: audioop.rms(raw[2 * k - 1600 : 2 * k + 1600], 2),
                )
                raw = raw[: 2 * low]
                count = low
            check(len(raw) == 2 * count, "bad_audio")
            v = call(db, d, "asr", len(chunks), lambda: ai.recognize(raw))
            check(v["stats"]["seconds"] == count / 16000, "cached_block")
            tag = "" if n <= MAX_BLOCK else f"B{len(chunks) + 1}-"
            segs = ai.rows(v, pos / 16000, tag)
            # Keep Qwen4's input unchanged. Only replace anonymous labels in the
            # reader transcript, never the source words, citations or timestamps.
            rows.extend(segs)
            grouped = voices.apply(raw, v)
            display.extend(ai.rows(v, pos / 16000, tag, grouped) if grouped else segs)
            chunks.append(
                dict(
                    offset=pos / 16000,
                    seconds=count / 16000,
                    text=v["transcript"],
                    grouping="local" if grouped else "original",
                )
            )
            pos += count
    for i, r in enumerate(rows, 1):
        r["id"] = i
    check(
        all(0 <= r["start"] <= r["end"] <= n / 16000 + 0.5 and r["text"].strip() for r in rows),
        "line_range",
    )
    check(len(rows) == len(display), "grouping_mismatch")
    for i, r in enumerate(display, 1):
        r["id"] = i
    atom(d / "transcript.json", dict(id=d.name, chunks=chunks, rows=display))
    atom(
        d / "transcript.txt",
        "\n".join(
            f"[{clock(r['start'])}] {r['speaker']}  {r['text']}" for r in display
        ),
    )
    status(db, d.name, "transcribed")
    return rows


def run(asr_only):
    db = init()
    with lock("worker"):
        todo = list(
            db.execute(
                "SELECT * FROM meetings WHERE state NOT IN ('ready','delivered') ORDER BY frame"
            )
        )
        for m in todo:
            key = m["id"]
            d = AUDIO / key
            if asr_only and m["state"] == "transcribed":
                continue
            try:
                from brief import pin

                pin(d)
                stamp = time.time()
                rows = transcribe(db, d)
                print(
                    json.dumps(
                        {
                            "id": key,
                            "stage": "transcribed",
                            "rows": len(rows),
                            "seconds": round(time.time() - stamp, 3),
                        }
                    ),
                    flush=True,
                )
                if not asr_only:
                    from minutes import finalize

                    finalize(db, d, rows, call)
            except ai.Busy:
                print("deferred_for_priority", flush=True)
                return 75
            except Exception as exc:
                with db:
                    db.execute(
                        "UPDATE meetings SET attempts=attempts+1,last_error=? WHERE id=?",
                        (type(exc).__name__, key),
                    )
                raise
    print(
        json.dumps(
            {
                "remaining": db.execute(
                    "SELECT count(*) FROM meetings WHERE state NOT IN ('ready','delivered')"
                ).fetchone()[0],
                "rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            }
        )
    )
    db.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--asr-only", action="store_true")
    sys.exit(run(p.parse_args().asr_only))
