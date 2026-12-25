"""Local IPC only. No listener, credentials or meeting content in the editor."""

import contextlib
import fcntl
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import brief
from core import atom, check, read
from ship import ROOT as POCKET
from ship import connect, private_home

APP = private_home()
DRAFTS = APP / "MinuteDrafts"


def rpc(data):
    cmd = (
        "set -eu; umask 077; cd "
        + POCKET
        + '; test "$(cat .identity)" = everrec-24-v1; exec python3 -IB brief.py'
    )
    raw = subprocess.check_output(
        [*connect(), cmd],
        input=json.dumps(data, ensure_ascii=False).encode(),
        stderr=subprocess.DEVNULL,
        timeout=16,
    )
    return json.loads(raw)


def saved(sha):
    check(isinstance(sha, str) and re.fullmatch("[0-9a-f]{64}", sha), "invalid_hash")
    doc = read(DRAFTS / (sha + ".json"))
    check(brief.digest(doc["template"]) == sha == doc["sha"], "corrupt_draft")
    return doc


def vault_rpc(q):
    command = (
        "set -eu; umask 077; ulimit -c 0; cd "
        + POCKET
        + '; test "$(cat .identity)" = everrec-24-v1; exec python3 -IB vault.py'
    )
    data = json.dumps(q, ensure_ascii=False).encode()
    check(len(data) <= 16384, "size")
    return json.loads(
        subprocess.check_output(
            [*connect(), command],
            input=data,
            stderr=subprocess.DEVNULL,
            timeout=125
            if q["op"] == "ask"
            else (80 if q["op"] in ("search", "memory_refresh", "boundary_suggest") else 25),
        )
    )


def manage_privacy(req, send=vault_rpc):
    import privacy

    op = req["op"]
    draft = APP / "PrivacyDraft.json"
    if op == "privacy_draft":
        check(not draft.is_symlink(), "invalid")
        exists = draft.is_file()
        config = privacy.rules(read(draft)) if exists else privacy.DEFAULT
        return dict(
            settings=config, exists=exists, draft=privacy.fingerprint(config) if exists else None
        )
    if op == "privacy_save":
        config = privacy.rules(req["settings"])
        # A second editor must not silently replace an older local draft.
        with contextlib.ExitStack() as stack:
            folder = os.open(APP, os.O_RDONLY)
            stack.callback(os.close, folder)
            fcntl.flock(folder, fcntl.LOCK_EX | fcntl.LOCK_NB)
            check(not draft.is_symlink(), "invalid")
            if "localBase" in req:
                previous = (
                    privacy.fingerprint(privacy.rules(read(draft))) if draft.is_file() else None
                )
                check(previous == req["localBase"], "draft_changed")
            atom(draft, config)
        return dict(settings=config, draft=privacy.fingerprint(config))
    if op == "privacy_apply":
        config = privacy.rules(read(draft))
        check(
            config == req["settings"] and privacy.fingerprint(config) == req["draft"],
            "draft_changed",
        )
    check(
        op
        in (
            "privacy_apply",
            "privacy_status",
            "enroll",
            "search",
            "ask",
            "memory_refresh",
            "memory_clear",
            "memory_open",
            "memory_status",
            "boundary_view",
            "boundary_suggest",
            "boundary_apply",
        ),
        "invalid_action",
    )
    if op == "boundary_apply":
        check(
            req.get("confirmed") is True
            and type(req.get("revision")) is str
            and req.get("action") in ("merge", "split", "undo"),
            "invalid",
        )
    if op in ("memory_refresh", "memory_clear"):
        check(req.get("confirmed") is True and type(req.get("revision")) == str, "invalid")
        req = {k: req[k] for k in ("op", "base", "revision")}
    if op == "ask":
        check(req.get("guarded") is True, "invalid")
        if req.get("legacy"):
            return dict(error="legacy")
        req = dict(req, review=bool(req.get("review", False)))
    if op in ("search", "ask"):
        check(
            req.get("strategy", "keyword") in ("keyword", "semantic", "hybrid"), "invalid_strategy"
        )
    result = send(req)
    if "error" in result:
        return result
    if op == "ask" and result.get("answer"):
        refs = result.get("refs")
        check(
            result.get("verbatim") is True and type(refs) == list and 0 < len(refs) <= 4,
            "unverified",
        )
        check(all(type(i) == int and 1 <= i <= len(result["items"]) for i in refs), "unverified")
        check(
            result["answer"] == "\n".join(result["items"][i - 1]["text"] for i in refs),
            "unverified",
        )
    if op in ("search", "ask") and "retrieval" not in result:
        result["retrieval"] = dict(
            used="keyword",
            requested=req.get("strategy", "keyword"),
            fallback="legacy" if req.get("strategy", "keyword") != "keyword" else None,
        )
    if op in ("privacy_apply", "enroll"):
        receipt = send(dict(op="privacy_status", offset=req.get("offset", 0)))
        check(receipt.get("sha") == result["sha"], "unconfirmed")
        if op == "privacy_apply":
            check(receipt["settings"] == config, "unconfirmed")
        return receipt
    return result


def preference(req):
    # Mac only. No query history or credentials.
    pref = APP / "RetrievalMode.json"
    if req["op"] == "strategy_save":
        check(req.get("strategy") in ("keyword", "semantic", "hybrid"), "invalid_strategy")
        atom(pref, {"strategy": req["strategy"]})
    try:
        value = read(pref)["strategy"] if pref.is_file() else "hybrid"
    except (KeyError, ValueError, OSError):
        value = "keyword"
    return dict(strategy=value if value in ("keyword", "semantic", "hybrid") else "keyword")


def handle(req, transfer=rpc):
    if req["op"] in ("view_read", "view_save"):
        path = APP / "DeskPreferences.json"
        if req["op"] == "view_save":
            check(req["language"] == "en" and type(req["review"]) is bool, "invalid")
            atom(path, dict(language=req["language"], review=req["review"]))
        prefs = read(path) if path.is_file() else {}
        return dict(language="en", review=prefs.get("review") is True)
    if req["op"] == "strategy_demo":
        return read(Path(__file__).resolve().with_name("retrieval_demo.json"))
    if req["op"] in ("strategy_read", "strategy_save"):
        return preference(req)
    if req["op"].startswith(("privacy_", "memory_", "boundary_")) or req["op"] in (
        "enroll",
        "search",
        "ask",
    ):
        return manage_privacy(req)
    DRAFTS.mkdir(mode=0o700, exist_ok=True)
    check(not DRAFTS.is_symlink() and DRAFTS.stat().st_uid == os.getuid(), "folder")
    op = req["op"]
    if op == "library":
        drafts = sorted([saved(p.stem) for p in DRAFTS.glob("*.json")], key=lambda x: -x["saved"])
        return dict(presets=brief.PRESETS, models=brief.MODELS, drafts=drafts)
    if op == "save":
        t = brief.valid(req["template"])
        digest = brief.digest(t)
        doc = dict(template=t, sha=digest, saved=int(time.time() * 1000))
        atom(DRAFTS / (digest + ".json"), doc)
        return saved(digest)
    if op == "inspect":
        q = dict(op=op)
    elif op == "publish":
        doc = saved(req["sha"])
        check(doc["template"] == req["template"] and type(req["version"]) == int, "draft_changed")
        q = dict(
            op=op,
            version=req["version"],
            base=req["base"],
            sha=doc["sha"],
            template=doc["template"],
        )
    else:
        raise ValueError("invalid_action")
    result = transfer(q)
    if result.get("error"):
        return dict(error="conflict" if result["error"] == "conflict" else "unavailable")
    brief.verify(result["active"])
    if result.get("previous"):
        brief.verify(result["previous"])
    if op == "publish":
        check(result["active"]["sha"] == doc["sha"], "unconfirmed")
        receipt = transfer(dict(op="inspect"))
        check(receipt == result, "unconfirmed")
    return result


def main():
    data = sys.stdin.buffer.read(32769)
    check(len(data) <= 32768, "size")
    return handle(json.loads(data))


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except (subprocess.SubprocessError, OSError):
        print('{"error":"offline"}')
    except Exception as err:
        print(
            json.dumps(
                dict(
                    error=str(err)
                    if str(err)
                    in (
                        "invalid_text",
                        "invalid_heading",
                        "duplicate_heading",
                        "invalid_section",
                        "draft_changed",
                        "unconfirmed",
                        "invalid_options",
                    )
                    else "invalid"
                )
            )
        )
