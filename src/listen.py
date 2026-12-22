"""Streaming Silero at 16 kHz, independent of the source. Accept a local WAV or a bounded PCM pipe."""

import argparse
import collections
import hashlib
import os
import resource
import shutil
import subprocess
import sys
import time
import uuid
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import json

from core import APP, AUDIO, JOB, ROOT, add, atom, check, init, lock, read, sha
from setup_vendor import MODEL_HASH

if sys.platform == "linux":
    check((APP / "vendor/onnxruntime/__init__.py").is_file(), "voice_runtime_missing")
    sys.path.insert(0, str(APP / "vendor"))
os.environ.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
import numpy as np
import onnxruntime as ort

if sys.platform == "linux":
    check(
        ort.__version__ == "1.20.1" and Path(ort.__file__).resolve().is_relative_to(APP / "vendor"),
        "voice_runtime_mismatch",
    )
RATE = 16000
S = 512
N = 2 * S
ROLL = 125  # 4 seconds
WINDOW = 94  # 3.008s
START = 44  # 1.408s of voice
END = 625  # 20 seconds
TAIL = 38
CAP = 225000  # 2 hours


class Silero:
    def __init__(self):
        m = APP / "silero_vad.onnx"
        check(
            m.is_file()
            and not m.is_symlink()
            and sha(m) == MODEL_HASH == read(APP / "lock.json")["silero"]["model_sha256"],
            "model_hash",
        )
        o = ort.SessionOptions()
        o.intra_op_num_threads = o.inter_op_num_threads = 1
        o.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.model = ort.InferenceSession(
            str(m), sess_options=o, providers=["CPUExecutionProvider"]
        )
        check(self.model.get_providers() == ["CPUExecutionProvider"], "cpu_provider")
        self.state = np.zeros((2, 1, 128), np.float32)
        self.input = np.zeros((1, 576), np.float32)
        self.rate = np.array(RATE, np.int64)

    def voice(self, raw):
        self.input[0, 64:] = np.frombuffer(raw, dtype="<i2") / 32768.0
        prob, self.state = self.model.run(
            None, {"input": self.input, "state": self.state, "sr": self.rate}
        )
        self.input[0, :64] = self.input[0, -64:]
        return prob.item() >= 0.5


def pack(db, d, reason, voiced, last, stop, keep):
    raw = d / "stream.pcm"
    cap = read(d / "open.json")
    n = min(keep, raw.stat().st_size // 2)
    check(n > 0 and n <= RATE * 7201, "bad_length")
    tmp = d / "meeting.partial"
    with raw.open("rb") as f, wave.open(str(tmp), "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        left = n * 2
        while left:
            b = f.read(min(262144, left))
            check(b, "short_pcm")
            w.writeframesraw(b)
            left -= len(b)
    with tmp.open("rb") as f:
        os.fsync(f.fileno())
    os.replace(tmp, d / "meeting.wav")
    cap.update(
        samples=n,
        seconds=round(n / RATE, 5),
        voice_s=round(voiced, 3),
        last_voice_s=last,
        sealed_at_s=stop,
        reason=reason,
        sha256=sha(d / "meeting.wav"),
        created=time.time(),
    )
    atom(d / "capture.json", cap)
    add(db, d)
    raw.unlink()
    return cap


def recover(db):
    for d in sorted(AUDIO.glob("m*-*")):
        if not JOB.fullmatch(d.name) or d.is_symlink():
            continue
        if (d / "capture.json").is_file():
            if not db.execute("SELECT 1 FROM meetings WHERE id=?", (d.name,)).fetchone():
                add(db, d)
            continue
        p = d / "stream.pcm"
        if not (d / "open.json").exists() or not p.is_file() or not p.stat().st_size:
            continue
        c = read(d / "open.json")
        if c["mode"] == "pipe":
            pack(db, d, "recovered", 0, None, None, p.stat().st_size // 2)
        else:
            # Interrupted replay can be reconstructed deterministically on rerun.
            d.rename(d.with_name(".interrupted-" + d.name + "-" + uuid.uuid4().hex[:6]))


class Split:
    def __init__(self, db, source, mode):
        self.db = db
        self.source = source
        self.mode = mode
        self.net = Silero()
        self.pre = collections.deque(maxlen=ROLL)
        self.hits = collections.deque(maxlen=WINDOW)
        self.results = []
        self.i = 0
        self.active = None

    def accept(self, raw):
        voiced = self.net.voice(raw)
        self.i += 1
        self.hits.append(voiced)
        if self.i % 312 == 1:
            check(shutil.disk_usage(ROOT).free > 20 * 2**30, "disk_guard")
        if not self.active:
            self.pre.append(raw)
            if sum(self.hits) < START:
                return
            self.start = self.i - len(self.pre)
            self.key = f"m{self.source[:16]}-{self.start * S:010d}"
            self.active = AUDIO / self.key
            self.voiced = sum(self.hits)
            self.last = self.i
            self.exists = (self.active / "capture.json").exists()
            if not self.exists:
                self.active.mkdir(mode=0o700)
                if self.mode == "pipe":
                    import privacy

                    privacy.seal(self.active)
                atom(
                    self.active / "open.json",
                    dict(
                        id=self.key,
                        source=self.source,
                        mode=self.mode,
                        start_sample=self.start * S,
                        start_s=self.start * S / RATE,
                        trigger_s=self.i * S / RATE,
                        detector="Silero VAD 6.2.0",
                        threshold=0.5,
                        quiet_s=20,
                        start_epoch=round(self.epoch + self.start * S / RATE, 3)
                        if hasattr(self, "epoch")
                        else None,
                    ),
                )
                self.f = (self.active / "stream.pcm").open("xb")
                self.f.write(b"".join(self.pre))
                self.flush()
            self.pre.clear()
            return
        self.voiced += voiced
        if not self.exists:
            self.f.write(raw)
            if self.i % 31 == 0:
                self.flush()
        if voiced and sum(list(self.hits)[-6:]) >= 3:
            self.last = self.i
        if self.i - self.last >= END:
            self.finish("quiet")
        elif self.i - self.start >= CAP:
            self.finish("limit")

    def flush(self):
        self.f.flush()
        os.fsync(self.f.fileno())

    def finish(self, why, pad=0):
        if not self.active:
            return
        n = ((self.last + TAIL if why == "quiet" else self.i) - self.start) * S - pad
        if self.exists:
            cap = read(self.active / "capture.json")
            check(
                n == cap["samples"]
                and cap["source"] == self.source
                and sha(self.active / "meeting.wav") == cap["sha256"],
                "replay_conflict",
            )
        else:
            self.flush()
            self.f.close()
            cap = pack(
                self.db,
                self.active,
                why,
                self.voiced * S / RATE,
                self.last * S / RATE,
                self.i * S / RATE,
                n,
            )
        self.results.append(cap)
        self.hits.clear()
        self.active = None


def stream(reader, db, key, mode, limit):
    gate = Split(db, key, mode)
    digest = hashlib.sha256()
    bytes_seen = 0
    pad = 0
    while bytes_seen < limit:
        b = reader.read(min(N, limit - bytes_seen))
        if not b:
            break
        check(len(b) % 2 == 0, "odd_samples")
        bytes_seen += len(b)
        digest.update(b)
        pad = (N - len(b)) // 2
        gate.accept(b.ljust(N, b"\x00"))
    gate.finish("end_of_input", pad)
    return dict(seconds=bytes_seen / 32000, pcm_sha256=digest.hexdigest(), captures=gate.results)


def main():
    p = argparse.ArgumentParser()
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--wav", type=Path)
    src.add_argument(
        "--stdin-seconds", type=int, help="16 kHz mono S16LE from an authorized source"
    )
    p.add_argument("--report", type=Path)
    args = p.parse_args()
    start = time.monotonic()
    cpu = time.process_time()
    db = init()
    with lock("input"):
        recover(db)
        if args.wav:
            check(args.wav.is_file() and not args.wav.is_symlink(), "wav_input")
            with wave.open(str(args.wav), "rb") as w:
                check(w.getparams()[:3] == (1, 2, RATE), "expected_mono_16k")
                expected = w.getnframes()
            key = sha(args.wav)
            with (
                args.wav.open("rb") as raw,
                subprocess.Popen(
                    [
                        "ffmpeg",
                        "-nostdin",
                        "-v",
                        "error",
                        "-threads",
                        "1",
                        "-protocol_whitelist",
                        "pipe",
                        "-f",
                        "wav",
                        "-i",
                        "pipe:0",
                        "-map",
                        "0:a:0",
                        "-ar",
                        "16000",
                        "-ac",
                        "1",
                        "-f",
                        "s16le",
                        "pipe:1",
                    ],
                    stdin=raw,
                    stdout=subprocess.PIPE,
                ) as proc,
            ):
                result = stream(proc.stdout, db, key, "wav", expected * 2 + N)
                check(
                    proc.wait() == 0 and result["seconds"] == expected / RATE, "ffmpeg_conversion"
                )
        else:
            check(1 <= args.stdin_seconds <= 86400, "duration")
            result = stream(
                sys.stdin.buffer, db, uuid.uuid4().hex, "pipe", args.stdin_seconds * 32000
            )
    result.update(
        input_id=key if args.wav else None,
        wall_s=round(time.monotonic() - start, 4),
        cpu_s=round(time.process_time() - cpu, 4),
        peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        ort=ort.__version__,
    )
    if args.report:
        atom(args.report, result)
    print(json.dumps(result))
    db.close()


if __name__ == "__main__":
    main()
