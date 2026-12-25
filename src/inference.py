"""Local-only Tiiny API. No automatic model loading, network fallback or credentials in logs."""

import http.client
import io
import json
import os
import re
import secrets
import sys
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import check

ASR = "Qwen/Qwen3-ASR-1.7B"
LLM = "Qwen/Qwen4-35B-A3B"
EMBEDDING = "Qwen/Qwen3-Vl-Embedding-2b"
LOCAL_MODELS = frozenset((ASR, LLM, EMBEDDING))


class Busy(Exception):
    pass


def token():
    path = Path.home() / ".config" / "everrec24" / "token"
    check(
        path.is_file()
        and not path.is_symlink()
        and path.stat().st_uid == os.getuid()
        and path.stat().st_mode & 0o077 == 0,
        "private_key_file_required",
    )
    value = path.read_text().strip()
    check(value and value.isascii() and not any(c.isspace() for c in value), "invalid_api_key")
    return value


def request(path, data=None, mime="application/json", timeout=15):
    c = http.client.HTTPConnection("127.0.0.1", 80, timeout=timeout)
    try:
        c.request(
            "GET" if data is None else "POST",
            path,
            data,
            headers={"Authorization": "Bearer " + token(), "Content-Type": mime},
        )
        r = c.getresponse()
        if r.status != 200:
            raise RuntimeError("Tiiny HTTP " + str(r.status))
        return json.loads(r.read(24 * 1024**2))
    finally:
        c.close()


def ready(which):
    check(which in LOCAL_MODELS, "unapproved_model")
    models = request("/api/v1/models/npu/status")
    if not any(
        m.get("model_id") == which and m.get("status") == "running" for m in models["models"]
    ):
        raise Busy("model_not_ready")


MOSS = "OpenMOSS-Team/MOSS-Transcribe-Diarize"


def _recognition(raw, model_id):
    check(model_id in (ASR, MOSS), "unapproved_model")
    f = io.BytesIO()
    with wave.open(f, "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        w.writeframes(raw)
    sep = "lite_" + secrets.token_hex(14)
    opts = dict(
        language="en",
        diarize="true",
        speaker_diarization="true",
        enable_speaker_diarization="true",
        enable_speaker_embedding="true",
        enable_forced_aligner="true",
        enable_vad="true",
    )
    head = "".join(
        f'--{sep}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
        for k, v in opts.items()
    )
    head += f'--{sep}\r\nContent-Disposition: form-data; name="audio"; filename="meeting.wav"\r\nContent-Type: audio/wav\r\n\r\n'
    payload = head.encode() + f.getvalue() + f"\r\n--{sep}--\r\n".encode()
    start = time.time()
    result = request(
        "/v1/asr/recognize?model=" + model_id,
        payload,
        "multipart/form-data; boundary=" + sep,
        260,
    )
    spent = round(time.time() - start, 4)
    return result, spent, start


def witness(raw):
    """Read only a running local model. Never start one or persist a second transcript."""
    status = request("/api/v1/models/npu/status")
    if not any(
        m.get("model_id") == MOSS and m.get("status") == "running"
        for m in status["models"]
    ):
        return None
    result, spent, _ = _recognition(raw, MOSS)
    check(
        result.get("is_final")
        and result["metadata"]["model_info"]["id"] == "moss_transcribe_diarize",
        "unexpected_asr",
    )
    segments = result["channel"]["alternatives"][0].get("segments", [])
    check(isinstance(segments, list) and len(segments) <= 2000, "bad_segments")
    output = []
    for seg in segments:
        a, b = float(seg["start"]), float(seg["end"])
        text = seg["text"]
        check(
            0 <= a <= b <= len(raw) / 32000 + 0.5
            and isinstance(text, str)
            and len(text) <= 4000,
            "bad_segments",
        )
        if text.strip():
            output.append((a, b, text))
    return output, spent


def recognize(raw):
    ready(ASR)
    result, spent, start = _recognition(raw, ASR)
    meta = result["metadata"]
    model = meta["model_info"]
    check(
        model["id"] == "qwen3_asr"
        and model["name"].lower().startswith("qwen3-asr-1.7b")
        and result.get("is_final"),
        "unexpected_asr",
    )
    a = result["channel"]["alternatives"][0]
    words = [
        {k: w.get(k) for k in ("speaker", "word", "start", "end")}
        for w in a.get("words", [])
        if (w.get("word") or "").strip()
    ]
    text = a["transcript"].strip()
    check(not text or words, "untimed_asr")
    for w in words:
        check(0 <= float(w["start"]) <= float(w["end"]) <= len(raw) / 32000 + 0.5, "asr_time")
    stats = dict(
        model=ASR,
        runtime=model["name"],
        started=start,
        elapsed_s=spent,
        seconds=len(raw) / 32000,
        words=len(words),
        labels=len({w["speaker"] for w in words if w["speaker"] is not None}),
        features={
            k: meta.get(k)
            for k in [
                "forced_aligner_enabled",
                "speaker_segmentation_enabled",
                "speaker_embedding_enabled",
                "vad_enabled",
            ]
        },
    )
    return dict(transcript=text, words=words, stats=stats)


def clean(t):
    return "".join(c.lower() for c in t if c.isalnum())


def rows(block, offset=0, tag="", grouped=None):
    words = block["words"]
    text = block["transcript"]
    if not words:
        return []
    offsets = [i for i, c in enumerate(text) if c.isalnum()] + [len(text)]
    keys = [clean(w["word"]) for w in words]
    pieces = []
    if "".join(keys) == clean(text) and all(keys):
        p = 0
        for key in keys:
            pieces.append(text[offsets[p] if p else 0 : offsets[p + len(key)]])
            p += len(key)
    else:
        pieces = [w["word"].strip() + " " for w in words]
    start = 0
    result = []
    for i, w in enumerate(words):
        n = words[i + 1] if i + 1 < len(words) else None
        elapsed = w["end"] - words[start]["start"]
        if (
            n
            and n["speaker"] == w["speaker"]
            and n["start"] - w["end"] < 0.85
            and elapsed < 14
            and not (elapsed >= 1.4 and re.search(r'[.!?]["’”]*\s*$', pieces[i]))
        ):
            continue
        label = tag + "S" + str(w["speaker"]) if w["speaker"] is not None else "Unknown"
        display = label
        if grouped is not None:
            candidates = {x["speaker"] for x in grouped["words"][start : i + 1]}
            # Keep row boundaries and source IDs stable for the notes and edits.
            display = (
                "V" + str(next(iter(candidates)) + 1)
                if len(candidates) == 1
                else "Unknown"
            )
        result.append(
            dict(
                start=round(offset + words[start]["start"], 3),
                end=round(offset + w["end"], 3),
                speaker=display,
                text="".join(pieces[start : i + 1]).strip(),
            )
        )
        start = i + 1
    return result


def summarize(lines, reduce=False, template=None):
    from brief import PRESETS, prompt

    t = template or PRESETS[0]
    system = prompt(t)
    model = t["model"]
    check(model == LLM, "unapproved_model")
    messages = [
        dict(
            role="system",
            content=system
            + (" Merge partial notes, preserving original source numbers." if reduce else ""),
        ),
        dict(role="user", content=json.dumps(lines, ensure_ascii=False, separators=(",", ":"))),
    ]
    req = dict(
        model=model,
        messages=messages,
        stream=False,
        max_tokens=1500 + 300 * len(t["sections"]),
        temperature=0.0,
        chat_template_kwargs=dict(enable_thinking=False),
        response_format={"type": "json_object"},
    )
    ready(model)
    start = time.time()
    response = request(
        "/v1/chat/completions", json.dumps(req, ensure_ascii=False).encode(), timeout=150
    )
    elapsed = round(time.time() - start, 4)
    check(response.get("model") in (None, model), "unexpected_model")
    answer = response["choices"][0]
    check(answer.get("finish_reason") != "length", "short_answer")
    c = answer["message"]["content"].strip()
    if c.startswith(chr(96) * 3):
        c = c.split("\n", 1)[1].rsplit(chr(96) * 3, 1)[0]
    obj = json.loads(c)
    use = response.get("usage") or {}
    return dict(
        notes=obj,
        stats=dict(
            started=start,
            elapsed_s=elapsed,
            model=model,
            reported_model=response.get("model"),
            prompt_tokens=use.get("prompt_tokens"),
            completion_tokens=use.get("completion_tokens"),
        ),
    )
