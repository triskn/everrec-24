"""Opt-in Pocket note index. Caller owns privacy.fence for the entire operation.
No transcript, plaintext note, query, generated answer or audio enters this database.
"""

import contextlib
import hashlib
import os
import re
import secrets
import sqlite3
import stat
import sys
import time

import privacy as p
import semantic as s
from core import JOB, check

VERSION = "notes1/" + s.MODEL + "/" + str(s.DIM)
CAP = 64
NAME = "meeting-memory.sqlite"


def location():
    return p.ROOT / NAME


def owned(path):
    a = path.lstat()
    check(
        stat.S_ISREG(a.st_mode)
        and a.st_uid == os.getuid()
        and a.st_nlink == 1
        and a.st_mode & 0o077 == 0,
        "unsafe_index",
    )


def files():
    for suffix in ("", "-journal", "-wal", "-shm"):
        x = p.ROOT / (NAME + suffix)
        if os.path.lexists(x):
            owned(x)
            yield x


def forget():
    for x in list(files()):
        x.unlink()


def npmod():
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    if str(p.APP / "vendor") not in sys.path:
        sys.path.insert(0, str(p.APP / "vendor"))
    import numpy as np

    return np


def token(salt, term):
    return "h" + hashlib.blake2b(term.encode(), key=salt, digest_size=16).hexdigest()


def stamp(row):
    return row["manifest"]


def eligible(db, policy):
    if policy["settings"]["kb"] == "off":
        return {}
    rows = {}
    for row in p.listrows(db):
        k = row["id"]
        d = p.AUDIO / k
        if not JOB.fullmatch(k) or not row["manifest"] or d.is_symlink() or not d.is_dir():
            continue
        if p.access(d, policy)[0] not in ("notes", "text"):
            continue
        rows[k] = row
    return rows


@contextlib.contextmanager
def index(create=False):
    path = location()
    list(files())
    if not path.exists() and not create:
        yield None
        return
    with contextlib.closing(sqlite3.connect(str(path), timeout=3)) as cx:
        owned(path)
        cx.row_factory = sqlite3.Row
        cx.executescript(
            "PRAGMA temp_store=MEMORY; PRAGMA secure_delete=ON; PRAGMA synchronous=FULL;"
        )
        if create:
            with cx:
                cx.execute(
                    "CREATE TABLE IF NOT EXISTS info (id INTEGER PRIMARY KEY, version TEXT, salt BLOB, rev TEXT, updated REAL)"
                )
                cx.execute(
                    "INSERT OR IGNORE INTO info VALUES (1,?,?,?,?)",
                    (VERSION, os.urandom(24), secrets.token_hex(12), 0),
                )
                cx.execute(
                    "CREATE TABLE IF NOT EXISTS meetings (id TEXT PRIMARY KEY, manifest TEXT, n INTEGER)"
                )
                cx.execute(
                    "CREATE TABLE IF NOT EXISTS entries (id TEXT, pos INTEGER, kind TEXT, vec BLOB, UNIQUE(id,pos))"
                )
                cx.execute("CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(body,heading)")
        check(cx.execute("select version from info where id=1").fetchone()[0] == VERSION, "rebuild")
        yield cx


def touch(cx):
    cx.execute("UPDATE info SET rev=?,updated=? WHERE id=1", (secrets.token_hex(12), time.time()))


def split(cx, rows):
    old = (
        {}
        if cx is None
        else {r["id"]: (r["manifest"], r["n"]) for r in cx.execute("select * from meetings")}
    )
    stale = {k for k, (h, _) in old.items() if k not in rows or stamp(rows[k]) != h}
    waiting = [k for k, r in rows.items() if k not in old or k in stale]
    return old, stale, waiting


def stats(cx, rows):
    old, stale, waiting = split(cx, rows)
    active = cx is not None
    info = cx.execute("select * from info").fetchone() if active else {}
    return dict(
        supported=True,
        enabled=active,
        ready=len(old) - len(stale),
        eligible=len(rows),
        pending=len(waiting),
        stale=len(stale),
        entries=sum(n for k, (_, n) in old.items() if k not in stale),
        revision=info["rev"] if active else "",
        updated=info["updated"] if active else 0,
        size=location().stat().st_size if active else 0,
    )


def status(db, policy):
    rows = eligible(db, policy)
    with index() as cx:
        return stats(cx, rows)


def prune(cx, rows):
    old, stale, waiting = split(cx, rows)
    if stale:
        with cx:
            for k in stale:
                cx.execute(
                    "delete from words where rowid in (select rowid from entries where id=?)", (k,)
                )
                cx.execute("delete from entries where id=?", (k,))
                cx.execute("delete from meetings where id=?", (k,))
            touch(cx)
    return waiting


def permission_changed(db, policy):
    # Exclusive privacy lock already held. Prefer losing a rebuildable index to keeping revoked vectors.
    if not os.path.lexists(location()):
        return
    if policy["settings"]["kb"] == "off":
        forget()
        return
    try:
        with index() as cx:
            prune(cx, eligible(db, policy))
    except Exception:
        forget()


def refresh(db, policy, q, v, encode=None):
    if q["op"] == "memory_clear":
        forget()
        return dict(memory=status(db, policy))
    check(q["op"] == "memory_refresh" and policy["settings"]["kb"] != "off", "disabled")
    rows = eligible(db, policy)
    with index() as cx:
        if stats(cx, rows)["revision"] != q["revision"]:
            return dict(error="conflict")
    if not rows:
        permission_changed(db, policy)
        return dict(memory=status(db, policy), changed=0)
    with index(True) as cx:
        waiting = prune(cx, rows)
        work = []
        seen = []
        bad = 0
        for k in waiting:
            try:
                doc = list(v.evidence(rows[k], "notes", "all"))
            except (ValueError, KeyError, OSError, TypeError):
                bad += 1
                continue
            if len(doc) > CAP or not doc:
                bad += 1
                continue
            if len(work) + len(doc) > CAP:
                break
            seen.append((k, stamp(rows[k]), len(doc)))
            work.extend((k, j, e) for j, e in enumerate(doc))
        if work:
            np = npmod()
            data = [s.doc_input(e) for _, _, e in work]
            try:
                vectors = (encode or s.encode_device)(data)
                check(len(vectors) == len(work), "count")
                blobs = [np.asarray(s.unit(u), dtype="<f4").tobytes() for u in vectors]
            except Exception:
                return dict(error="embedding", memory=stats(cx, rows))
            salt = cx.execute("select salt from info").fetchone()[0]

            def convert(x):
                return " ".join(token(salt, w) for w in v.terms(x))

            with cx:
                cx.executemany("INSERT INTO meetings VALUES (?,?,?)", seen)
                for (k, j, e), b in zip(work, blobs):
                    n = cx.execute(
                        "insert into entries values (?,?,?,?)", (k, j, e["kind"], b)
                    ).lastrowid
                    cx.execute(
                        "insert into words(rowid,body,heading) values(?,?,?)",
                        (n, convert(e["text"]), convert(e["title"] + " " + e["label"])),
                    )
                touch(cx)
        return dict(memory=stats(cx, rows), changed=len(work), skipped=bad)


def detail(db, policy, q, v):
    k = q.get("id", "")
    check(JOB.fullmatch(k), "invalid")
    row = next((r for r in p.listrows(db) if r["id"] == k), None)
    if not row or p.access(p.AUDIO / k, policy)[0] == "off":
        return dict(error="disabled")
    if q.get("indexed"):
        with index() as cx:
            if (
                cx is None
                or not cx.execute(
                    "select 1 from meetings where id=? and manifest=?", (k, row["manifest"])
                ).fetchone()
            ):
                return dict(error="conflict")
    return dict(items=note(row, v), duration=round(row["samples"] / 16000))


def note(row, v):
    items = list(v.evidence(row, "notes", "all"))
    todos = v.files(row)("minutes.json").get("todos", [])
    for item, t in zip((x for x in items if x["kind"] == "todos"), todos):
        item.update(
            owner=str(t.get("owner") or "")[:140],
            due=str(t.get("due") or "")[:160],
            task=str(t["text"])[:650],
        )
    return items


def search(db, policy, q, now, v, encode=None):
    query = q["query"].strip()
    check(len(query) <= 320 and not any(ord(x) < 32 for x in query), "bad_query")
    check(query or q["op"] != "ask", "empty")
    method = q.get("strategy", "keyword")
    check(method in s.MODES, "strategy")
    kind = q["kind"]
    period = q["period"]
    check(
        kind in ("all", "decisions", "todos", "overview", "section")
        and period in ("all", "today", "week", "last", "month", "quarter", "year"),
        "filter",
    )
    if period == "all":
        for rx, name in [
            ("上周|上星期|last week", "last"),
            ("本周|这周|this week", "week"),
            ("今天|today", "today"),
        ]:
            if re.search(rx, query, re.I):
                period = name
                break
    if kind == "all":
        if re.search(r"行动项|待办|谁负责|action items?|assigned to", query, re.I):
            kind = "todos"
        elif re.search(r"决策|决定|\bdecisions?\b", query, re.I):
            kind = "decisions"
    rows = eligible(db, policy)
    with index() as cx:
        if cx is None:
            return dict(error="index_off")
        m = stats(cx, rows)
        old, stale, pending = split(cx, rows)
        allowed = {
            k
            for k, r in rows.items()
            if k in old
            and k not in stale
            and v.inside(r["created"] - r["samples"] / 16000, period, now)
        }
        if q["op"] == "ask" and (pending or stale):
            return dict(
                reason="incomplete",
                items=[],
                memory=m,
                meetings=len(allowed),
                skipped=0,
                retrieval=dict(used="empty"),
            )
        # Never involve stale or unapproved meetings in ranking.
        cx.execute("CREATE TEMP TABLE allowed(k TEXT PRIMARY KEY)")
        cx.executemany("INSERT INTO allowed VALUES(?)", [(k,) for k in allowed])
        order = {k: j for j, k in enumerate(rows)}
        parts = " from entries e join allowed a on e.id=a.k"
        filt = "" if kind == "all" else " where e.kind=?"
        args = [] if kind == "all" else [kind]
        items = cx.execute("select e.rowid,e.id,e.pos" + parts + filt, args).fetchall()
        byid = {i[0]: i for i in items}
        chronological = lambda n: (order[byid[n][1]], byid[n][2])
        rank = sorted(byid, key=chronological)
        meta = dict(
            used="list" if rank else "empty", requested=method, candidates=len(rank), indexed=True
        )
        sims = {}
        lexical = []
        ids = s.identifiers(query)
        if rank and query:
            salt = cx.execute("select salt from info").fetchone()[0]
            tokens = [token(salt, w) for w in v.terms(query)[:64]]
            if tokens:
                # Filter date and type before taking the top results.
                expr = " OR ".join(tokens)
                hit = cx.execute(
                    "select rowid,bm25(words,4.0,0.6) from words where words match ? order by 2,rowid",
                    (expr,),
                )
                lexical = [r[0] for r in hit if r[0] in byid][:300]
            meta["used"] = "keyword"
            rank = lexical
            if method != "keyword":
                try:
                    np = npmod()
                    vec = (encode or s.encode_device)([s.query_input(query)])
                    check(len(vec) == 1, "bad_query_vector")
                    x = np.asarray(s.unit(vec[0]), dtype="<f4")
                    cur = cx.execute("select e.rowid,e.vec" + parts + filt, args)
                    while chunk := cur.fetchmany(512):
                        mat = np.frombuffer(b"".join(row[1] for row in chunk), dtype="<f4").reshape(
                            len(chunk), s.DIM
                        )
                        scores = np.einsum("ij,j->i", mat, x)
                        check(np.isfinite(scores).all(), "index_vector")
                        sims.update((row[0], float(w)) for row, w in zip(chunk, scores))
                    sim = sorted(
                        (j for j in sims if sims[j] >= s.FLOOR),
                        key=lambda j: (-sims[j], chronological(j)),
                    )
                    rank = sim
                    if method == "hybrid":
                        weight = {}
                        for group, w in ((lexical, 0.85), (sim, 1.0)):
                            for j, n in enumerate(group, 1):
                                weight[n] = weight.get(n, 0) + w / (8 + j)
                        rank = sorted(
                            weight, key=lambda j: (-weight[j], -sims[j], chronological(j))
                        )
                    meta.update(used=method, dimensions=s.DIM)
                except Exception as ex:
                    sims = {}
                    rank = lexical
                    meta.update(
                        used="keyword",
                        fallback="timeout" if isinstance(ex, TimeoutError) else "unavailable",
                    )
            if ids and method == "hybrid":
                # Intersect literal reference identifiers before loading the notes.
                exact = set(byid)
                for val in ids:
                    words = [token(salt, w) for w in v.terms(val)]
                    if words:
                        exact.intersection_update(
                            row[0]
                            for row in cx.execute(
                                "select rowid from words where words match ?",
                                (" AND ".join(words),),
                            )
                        )
                rank = [n for n in rank if n in exact]
        if q.get("timeline"):
            rank = sorted(rank[:120], key=chronological)
        skip = q.get("offset", 0)
        check(type(skip) == int and 0 <= skip <= 1000000, "bad_offset")
        if not query:
            meta.update(total=len(rank), offset=skip)
            rank = rank[skip : skip + 30]
        hits = []
        bad = set()
        loaded = {}
        cap = 12 if q["op"] == "ask" else 30
        for n in rank:
            _, k, j = byid[n]
            if k in bad:
                continue
            try:
                if k not in loaded:
                    loaded[k] = list(v.evidence(rows[k], "notes", "all"))
                it = loaded[k][j]
            except (IndexError, KeyError, TypeError, OSError, ValueError):
                bad.add(k)
                continue
            if (
                ids
                and method == "hybrid"
                and not ids <= s.identifiers(it["title"] + " " + it["text"])
            ):
                continue
            hits.append(it)
            if len(hits) >= cap:
                break
        return dict(items=hits, retrieval=meta, meetings=len(allowed), skipped=len(bad), memory=m)
