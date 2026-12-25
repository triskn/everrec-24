"""Checks on generated fields. Audio labels are never interpreted as names."""

import re

WORD = re.compile(r"[\w]+(?:['’\-][\w]+)*", re.UNICODE)
DAY = re.compile(
    r"\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b", re.I
)
AMOUNT = re.compile(
    r"(?<!\w)(?:[$€£]\s*\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s*(?:USD|EUR|GBP|dollars?|euros?|pounds?))\b",
    re.I,
)
HANDOFF = re.compile(
    r"(?:^|[.!?]\s+)([A-Z][A-Za-z'’\-]{1,30}(?: [A-Z][A-Za-z'’\-]{1,30})?)\s+(?:will|shall|agreed to|is going to|is responsible for|has agreed to)\s+([^.!?]+)"
)
STOP = set(
    "a an to is the and of for on we i you he she they it this by in at will with be please".split()
)


def words(text):
    return [w.casefold() for w in WORD.findall(text or "")]


def contains(body, phrase):
    return bool(phrase) and any(
        body[i : i + len(phrase)] == phrase for i in range(len(body) - len(phrase) + 1)
    )


def weekdays(s):
    return {x.casefold() for x in DAY.findall(s or "")}


def money(s):
    return {re.sub(r"[,\s]", "", m.casefold()) for m in AMOUNT.findall(s or "")}


def mismatch(task, cited, alternatives):
    """Require an explicit alternate handoff at a matching time and task.

    A dropped line, silence or unrelated action on the same day is insufficient.
    Never copy an alternate name into the note.
    """
    owner = words(task.get("owner"))
    if not owner or not cited or not alternatives:
        return False
    keywords = set(words(task["text"])) - STOP - set(owner) - weekdays(task["text"])
    deadline = weekdays(task.get("due"))
    if len(keywords) < 2:
        return False
    for line in cited:
        if not contains(words(line["text"]), owner):
            continue
        for start, end, text in alternatives:
            if start > line["end"] + 0.45 or end < line["start"] - 0.45:
                continue
            for m in HANDOFF.finditer(text):
                alt = words(m.group(1))
                if not alt or set(alt) & (set(owner) | STOP):
                    continue
                details = m.group(2)
                if deadline and not (deadline & weekdays(details)):
                    continue
                if len(keywords & set(words(details))) >= 2:
                    return True
    return False


def check_notes(notes, rows, alternatives=()):
    source = {row["id"]: row for row in rows}
    for key in ("todos", "decisions"):
        for item in notes.get(key, []):
            lines = [source[j] for j in item.get("refs", []) if j in source]
            cited = " ".join(r["text"] for r in lines)
            flags = []
            if key == "todos":
                owner = item.get("owner")
                if owner and not any(
                    contains(words(r["text"]), words(owner)) for r in lines
                ):
                    flags.append("owner")
                elif owner and mismatch(item, lines, alternatives):
                    flags.append("conflict")
                if "owner" in flags or "conflict" in flags:
                    item["text"] = re.sub(
                        r"(?<!\w)" + re.escape(owner) + r"(?!\w)",
                        "[owner unconfirmed]",
                        item["text"],
                        flags=re.I,
                    )
                    item["owner"] = None
                due = item.get("due")
                if weekdays(due) - weekdays(cited):
                    flags.append("deadline")
                    item["due"] = None
                    item["text"] = DAY.sub(
                        lambda m: "[day unconfirmed]"
                        if m.group().casefold() not in weekdays(cited)
                        else m.group(),
                        item["text"],
                    )
            if money(item["text"]) - money(cited):
                flags.append("amount")
            if flags:
                item["checks"] = flags
                item["verify"] = True
    return notes


def message(item):
    flags = set(item.get("checks") or [])
    parts = []
    if flags & {"owner", "conflict"}:
        parts.append("owner")
    if "deadline" in flags:
        parts.append("deadline")
    if "amount" in flags:
        parts.append("amount")
    return "Check " + " and ".join(parts) if parts else ""


def possible_gaps(notes, rows, alternatives):
    """Suggest listening times only. Never insert words from a second transcript."""
    if not rows or not alternatives:
        return []
    markers = []
    tasks = [set(words(t["text"])) for t in notes.get("todos", [])]
    for a, b, text in sorted(alternatives):
        if not 0.75 <= b - a <= 12 or a > rows[-1]["end"] + 1:
            continue
        for match in HANDOFF.finditer(text):
            name = set(words(match.group(1)))
            body = match.group(2)
            days = weekdays(body)
            keywords = set(words(body)) - days - STOP
            if (
                name & STOP
                or len(days) != 1
                or len(keywords) < 2
                or any(len(keywords & task) >= 2 for task in tasks)
            ):
                continue
            nearby = [
                r for r in rows if r["end"] >= a - 0.45 and r["start"] <= b + 0.45
            ]
            if (
                not nearby
                or len(keywords & set(words(" ".join(r["text"] for r in nearby)))) >= 2
            ):
                continue
            if markers and a - markers[-1] < 1.5:
                continue
            markers.append(round(a, 2))
            if len(markers) == 6:
                return markers
    return markers
