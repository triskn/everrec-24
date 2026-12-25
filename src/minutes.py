"""Grounded English minutes with paragraph references. No remote provider."""

import html
import json
import re
import time

import brief
import note_checks
import inference as ai
from core import ARTIFACTS, atom, check, clock, read, sha


def validate(m, valid, template=None):
    check(
        isinstance(m, dict) and isinstance(m.get("summary"), str) and m["summary"].strip(),
        "summary_schema",
    )
    title = m.get("title")
    named = isinstance(title, str) and bool(title.strip())
    out = {"title": title.strip() if named else "Untitled meeting", "summary": m["summary"].strip()}
    if not named:
        out["title_source"] = "default"
    extra = (template or {}).get("sections", [])
    for name in ["decisions", "todos"] + ["s" + str(i + 1) for i in range(len(extra))]:
        values = m.get(name)
        if values is None:
            values = []
        check(isinstance(values, list), "list_expected")
        out[name] = []
        for x in values:
            if isinstance(x, str):
                x = dict(text=x, refs=[])
            check(isinstance(x, dict), "note_type")
            check(isinstance(x.get("text"), str) and x["text"].strip(), "empty_note")
            item = dict(text=x["text"].strip())
            if name == "todos":
                for k in ("owner", "due"):
                    t = x.get(k)
                    item[k] = (
                        str(t).strip()
                        if t and str(t).lower() not in ("none", "null", "n/a")
                        else None
                    )
            refs = x.get("refs") or []
            if isinstance(refs, (str, int)):
                refs = [refs]
            check(isinstance(refs, list), "refs_type")
            item["refs"] = sorted({int(v) for v in refs if str(v).isdigit() and int(v) in valid})
            if not item["refs"]:
                item["verify"] = True
            out[name].append(item)
    if template:
        for i in range(len(extra)):
            key = "s" + str(i + 1)
            check(key in m, "missing_section")
    return out


DAY = r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)"
WHEN = re.compile(
    r"\b(?:by |on )?("
    + DAY
    + r") (morning|afternoon|evening)\b|\b(before lunch) on ("
    + DAY
    + r")\b",
    re.I,
)


def recover_deadlines(result, rows):
    """Only restore an explicit English time from the action and corroborating cited speech."""
    source = {r["id"]: r["text"] for r in rows}
    for task in result["todos"]:
        if task.get("due") or not task["refs"]:
            continue
        text = task["text"]
        hits = list(WHEN.finditer(text))
        if len(hits) != 1 or len(re.findall(r"\b" + DAY + r"\b", text, re.I)) != 1:
            continue
        hit = hits[0]
        if not re.match(r"(by |on |before lunch)", hit.group(), re.I):
            continue
        if re.search(
            r"\b(not|never|no|earlier|later|next|last|instead|until|cancelled|canceled|maybe|might|could|after|unless|postponed)\b",
            text,
            re.I,
        ):
            continue
        day, part, lunch, day2 = hit.groups()
        for j in task["refs"]:
            line = source.get(j, "")
            if re.search(
                r"\b(not|never|no|cancelled|canceled|next|last|until|unless|postponed)\b",
                line,
                re.I,
            ):
                continue
            if day:
                phrase = re.search(r"\b(?:by|on) (" + day + " " + part + r")\b", line, re.I)
                if not phrase:
                    continue
                value = phrase[1]
            else:
                if len(re.findall(r"\b" + DAY + r"\b", line, re.I)) != 1:
                    continue
                if not re.search(r"\bon " + day2 + r"\b[^.?!]*\bbefore lunch\b", line, re.I):
                    continue
                value = hit.group()
            task.update(due=value, due_source="action_and_reference", due_ref=j)
            break
    return result


def minutes(db, d, rows, call):
    rev = brief.pin(d)
    template = rev["template"]

    def finish(result):
        recover_deadlines(result, rows)
        result["policy"] = dict(
            name=template["name"],
            version=rev["version"],
            sha=rev["sha"],
            language=template["language"],
            model=template["model"],
        )
        result["sections"] = [
            dict(label=s["label"], items=result.pop("s" + str(i + 1), []))
            for i, s in enumerate(template["sections"])
        ]
        return result

    if not rows:
        return finish(
            dict(title="No speech", summary="No timed words detected.", decisions=[], todos=[])
        )

    def block(lines, i, merge=False):
        allowed = {r["id"] for r in rows} if merge else {r[0] for r in lines}

        def infer():
            response = ai.summarize(lines, merge, template)
            validate(response["notes"], allowed, template)
            return response

        response = call(db, d, "summary", i, infer)
        return validate(response["notes"], allowed, template)

    # Bound context for longer recordings. Each sub-call has its own durable receipt.
    batches = []
    current = []
    size = 0
    for r in rows:
        if size + len(r["text"]) > 22000:
            batches.append(current)
            current = []
            size = 0
        current.append([r["id"], r["speaker"], r["text"], clock(r["start"])])
        size += len(r["text"]) + 20
    if current:
        batches.append(current)
    out = [block(b, i) for i, b in enumerate(batches)]
    count = len(out)
    while len(out) > 1:
        merged = []
        for k in range(0, len(out), 5):
            merged.append(block(out[k : k + 5], count, True))
            count += 1
        out = merged
    return finish(out[0])


def md(x):
    return re.sub(
        r"([\\!`*_\[\]#|()])", r"\\\1", html.escape(" ".join(str(x).split()), quote=False)
    )


def check_actions(d, notes, rows):
    """Check citations first. MOSS is optional and receives only local PCM."""
    import wave

    checks = []
    elapsed = 0.0
    used = 0
    state = "not_needed"
    if any(t.get("refs") for t in notes.get("todos", [])):
        wanted = {
            j for t in notes["todos"] for j in t.get("refs", [])
        }
        times = [r["start"] for r in rows if r["id"] in wanted]
        try:
            chunks = read(d / "transcript.json")["chunks"]
            with wave.open(str(d / "meeting.wav"), "rb") as f:
                check(f.getparams()[:3] == (1, 2, 16000), "wav")
                for chunk in chunks:
                    offset = chunk["offset"]
                    if not any(offset <= t < offset + chunk["seconds"] for t in times):
                        continue
                    count = round(chunk["seconds"] * 16000)
                    check(0 < count <= 150 * 16000, "bad_block")
                    f.setpos(round(offset * 16000))
                    alt = ai.witness(f.readframes(count))
                    if alt is None:
                        state = "partial" if used else "not_running"
                        break
                    segments, spent = alt
                    checks.extend((a + offset, b + offset, t) for a, b, t in segments)
                    elapsed += spent
                    used += 1
                    state = "checked"
        except Exception:
            # An optional model or missing segment must never block the primary notes.
            state = "partial" if used else "unavailable"
    # Timestamps alone travel with the note. A second hypothesis must never
    # silently create an action or become a searchable quote.
    markers = note_checks.possible_gaps(notes, rows, checks)
    if markers:
        notes["audio_checks_ms"] = [int(round(t * 1000)) for t in markers]
    note_checks.check_notes(notes, rows, checks)
    notes["cross_check"] = dict(state=state, blocks=used, elapsed_s=round(elapsed, 4))


def finalize(db, d, rows, call):
    with db:
        db.execute("UPDATE meetings SET state='summarizing' WHERE id=?", (d.name,))
    m = minutes(db, d, rows, call)
    check_actions(d, m, rows)
    atom(d / "minutes.json", m)
    doc = [
        "# " + md(m["title"]),
        "",
        md(m["summary"]),
        "",
        "[Audio](meeting.wav) · [Transcript](transcript.txt)",
    ]
    if m.get("audio_checks_ms"):
        times = ", ".join(clock(t / 1000) for t in m["audio_checks_ms"])
        doc.extend(["", "**Check audio** · " + times,
                    "A second transcript suggests a possible missed task. "
                    "Review the original audio if it is still available."])
    policy = m["policy"]
    doc.extend(
        [
            "",
            md(
                "EverRec 24 · "
                + policy["name"]
                + " · v"
                + str(policy["version"])
                + " · "
                + policy["sha"][:10]
            ),
        ]
    )
    groups = [
        ("decisions", "Decisions", m["decisions"]),
        ("todos", "Actions", m["todos"]),
    ]
    groups.extend(("extra", s["label"], s["items"]) for s in m["sections"])
    for cat, h, items in groups:
        doc.extend(["", "## " + md(h), ""])
        if not items:
            doc.append("None noted.")
        for x in items:
            ref = ", ".join(clock(rows[j - 1]["start"]) for j in x["refs"]) or "Check source"
            doc.append(
                ("- [ ] " if cat == "todos" else "- ")
                + " · ".join(
                    md(q)
                    for q in (
                        note_checks.message(x),
                        x.get("owner"),
                        x["text"],
                        x.get("due"),
                        ref,
                    )
                    if q
                )
            )
    atom(d / "minutes.md", "\n".join(doc))
    timing = [
        dict(stage=r["stage"], part=r["part"], **json.loads(r["receipt"]))
        for r in db.execute("SELECT * FROM calls WHERE id=? ORDER BY stage,part", (d.name,))
    ]
    atom(d / "timing.json", timing)
    hashes = {name: sha(d / name) for name in ARTIFACTS}
    check(hashes["meeting.wav"] == read(d / "capture.json")["sha256"], "wav_changed")
    atom(d / "manifest.json", hashes)
    with db:
        db.execute(
            "UPDATE meetings SET state='ready',done=?,summary=?,manifest=?,last_error=NULL WHERE id=?",
            (time.time(), m["title"], sha(d / "manifest.json"), d.name),
        )
    print(
        json.dumps(
            dict(
                id=d.name,
                stage="ready",
                decisions=len(m["decisions"]),
                actions=len(m["todos"]),
                calls=len(timing),
            )
        ),
        flush=True,
    )
