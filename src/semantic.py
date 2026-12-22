"""EverRec search. Device API is loopback only. All user vectors die with this request."""

import json
import math
import re
import time

from core import check

MODEL = "Qwen/Qwen3-Vl-Embedding-2b"
DIM = 768
LIMIT = 192
BATCH = 8
FLOOR = 0.32
MODES = ("keyword", "semantic", "hybrid")
VERSION = "semantic-1"


def capabilities():
    return dict(version=VERSION, strategies=list(MODES), model=MODEL, dimensions=DIM, limit=LIMIT)


def clean(s):
    # Never introduce model-control tokens from the transcript.
    return " ".join(s.replace("<|", "< |").replace("|>", "| >").split())


def query_input(question):
    # The embedding API receives the question itself. Do not put a second instruction into the user's text.
    return clean(question)


def doc_input(entry):
    return clean(entry["title"][:140]) + "\n" + clean(entry["text"][:650])


def unit(xs):
    check(
        type(xs) in (list, tuple)
        and len(xs) == DIM
        and all(type(x) in (float, int) and math.isfinite(x) for x in xs),
        "bad_embedding",
    )
    l = math.hypot(*xs)
    check(math.isfinite(l) and l > 1e-8, "zero_embedding")
    return [x / l for x in xs]


def unpack(response, count):
    check(
        type(response) == dict and response.get("model", MODEL).casefold() == MODEL.casefold(),
        "embedding_id",
    )
    items = response["data"]
    check(type(items) == list and len(items) == count, "batch_length")
    out = [None] * count
    for r in items:
        i = r.get("index", 0 if count == 1 else None)
        check(type(i) == int and 0 <= i < count and out[i] is None, "embedding_order")
        out[i] = unit(r["embedding"])
    return out


def encode_device(texts):
    import inference as ai

    ai.ready(MODEL)
    deadline = time.monotonic() + 24

    def call(chunk):
        left = deadline - time.monotonic()
        if left < 0.25:
            raise TimeoutError("embedding_budget")
        obj = dict(model=MODEL, input=chunk[0] if len(chunk) == 1 else chunk, dimensions=DIM)
        data = ai.request(
            "/v1/embeddings", json.dumps(obj, ensure_ascii=False).encode(), timeout=min(left, 12)
        )
        return unpack(data, len(chunk))

    # Some builds only implement the single-string contract. Never retry timeouts or change provider.
    # Keep the query separate. Document padding and batch boundaries stay independent of its length.
    features = call(texts[:1]) if texts else []
    size = BATCH
    while len(features) < len(texts):
        chunk = texts[len(features) : len(features) + size]
        try:
            features.extend(call(chunk))
        except (RuntimeError, ValueError) as e:
            if len(chunk) == 1 or str(e) not in (
                "Tiiny HTTP 400",
                "Tiiny HTTP 422",
                "batch_length",
                "embedding_order",
            ):
                raise
            size = 1
    return features


def similarities(text, entries, encode):
    inputs = [query_input(text)] + [doc_input(x) for x in entries]
    # Deduplicate within this authorized request only.
    strings = list(dict.fromkeys(inputs))
    vectors = encode(strings)
    check(len(vectors) == len(strings), "embedding_count")
    lookup = {t: unit(v) for t, v in zip(strings, vectors)}
    q = lookup[inputs[0]]
    return [max(-1.0, min(1.0, math.fsum(a * b for a, b in zip(q, lookup[t])))) for t in inputs[1:]]


def identifiers(q):
    return {
        m.group().casefold()
        for m in re.finditer(
            r"(?<![a-zA-Z0-9])(?:[A-Za-z]{1,12}[-_]\d{2,12}|\d{3,12})(?![a-zA-Z0-9])", q
        )
    }


def order(query, entries, lexical, scores, method):
    ids = identifiers(query)

    def matches(i):
        return ids <= identifiers(entries[i]["title"] + " " + entries[i]["text"])

    semantic = sorted(
        (i for i, x in enumerate(scores) if x >= FLOOR), key=lambda i: (-scores[i], i)
    )
    if method == "semantic":
        return semantic
    # Rank fusion keeps BM25 and cosine scales independent. Exact reference codes win.
    rank = {}
    for values, weight in ((lexical, 0.85), (semantic, 1.0)):
        for pos, i in enumerate(values, 1):
            rank[i] = rank.get(i, 0) + weight / (8 + pos)
    if ids:
        hits = [i for i in range(len(entries)) if matches(i)]
        if not hits:
            return []
        return sorted(hits, key=lambda i: (-rank.get(i, 0), -scores[i], i))
    return sorted(rank, key=lambda i: (-rank[i], -scores[i], i))


def retrieve(query, entries, lexical, strategy, encode=None):
    check(strategy in MODES, "strategy")
    meta = dict(requested=strategy, used="keyword", candidates=len(entries))
    if strategy == "keyword" or not entries or not query.strip():
        if not query.strip():
            meta.update(used="list")
        if not entries:
            meta.update(used="empty")
        return lexical, meta
    if len(entries) > LIMIT:
        meta.update(fallback="limit")
        return lexical, meta
    start = time.monotonic()
    try:
        sims = similarities(query, entries, encode or encode_device)
        ranked = order(query, entries, lexical, sims, strategy)
        meta.update(
            used=strategy,
            model=MODEL,
            dimensions=DIM,
            elapsed_ms=round((time.monotonic() - start) * 1000),
        )
        return ranked, meta
    except Exception as exc:
        meta.update(fallback="timeout" if isinstance(exc, TimeoutError) else "unavailable")
        return lexical, meta
