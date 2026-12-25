"""Synthetic local tests. No device, microphone, model download, or real user profile."""

import json
import tempfile
import unittest
from pathlib import Path

from test_workflow import checkout, run

FIXTURE = """
import core, privacy as p, vault, boundaries as edits, memory_index as mi, inference as ai
import json, sys
from unittest.mock import patch

def forbid(event, args):
    if event.startswith("socket.") or event in ("subprocess.Popen", "os.system"):
        raise AssertionError("external action")
sys.addaudithook(forbid)
db=core.init()
(core.ROOT/"live").mkdir()
core.atom(p.PAUSE,{})
core.atom(p.PAUSE.with_name("input.json"),dict(phase="paused"))
def policy():
    return p.current()
def change(q):
    return vault.handle(dict(q,base=policy()["sha"]))
def enroll(key,access):
    return change(dict(op="enroll",id=key,scope=access))
def make(num,at,topic,title=None):
    key = f"m{num:016x}-0000000000"
    folder = core.AUDIO / key
    folder.mkdir()
    p.seal(folder)
    core.atom(folder/"meeting.wav",b"fake")
    core.atom(folder/"capture.json",dict(id=key,start_epoch=at,created=at+60,source=f"{num:032x}",start_sample=0,
        samples=960000,sha256=core.sha(folder/"meeting.wav"),mode="pipe"))
    lines=[dict(id=i,start=t,end=t+2,speaker="S1",text="raw secret "+str(i)) for i,t in enumerate([1,12,30,49],1)]
    core.atom(folder/"transcript.json",dict(rows=lines))
    core.atom(folder/"minutes.json",dict(title=title or topic,summary="Original "+topic,
        decisions=[dict(text=topic+" badges",refs=[1]),dict(text=topic+" catering",refs=[3])],
        todos=[dict(text="Send "+topic+" results",refs=[4],owner="Nora",due="Monday")],
        sections=[dict(label="Open",items=[dict(text="Check seats",refs=[2,3])])]))
    core.atom(folder/"manifest.json",{name:core.sha(folder/name) for name in ["meeting.wav","capture.json","transcript.json","minutes.json"]})
    core.add(db,folder)
    with db:
        db.execute("update meetings set state='ready',manifest=? where id=?",(core.sha(folder/"manifest.json"),key))
    return key

cfg=dict(p.DEFAULT,share="text",kb="text",auto=False)
core.atom(p.CONFIG,p.revision(1,cfg,{}))
a=make(1,100000,"Atlas")
b=make(2,100150,"Venue")
c=make(3,105000,"Confidential")
enroll(a,"notes")
enroll(b,"notes")
def view(k):
    return change(dict(op="boundary_view",id=k))
def apply(k,op,**kw):
    return change(dict(op="boundary_apply",id=k,revision=view(k)["revision"],action=op,confirmed=True,**kw))
def scan(kind="overview",q="",indexed=False):
    return change(dict(op="search",query=q,period="all",kind=kind,desk=True,indexed=indexed))
def open_note(k):
    return change(dict(op="memory_open",id=k))
def originals():
    return {str(f):core.sha(f) for f in core.AUDIO.glob("*/*") if f.is_file()}
"""


class BoundaryTests(unittest.TestCase):
    def check_flow(self, code):
        with tempfile.TemporaryDirectory() as tmp:
            run(checkout(Path(tmp)), FIXTURE + code)

    def test_browser_replays_only_synthetic_notes_and_cited_times(self):
        html = (Path(__file__).resolve().parents[1] / "demo.html").read_text()
        clips, _ = json.JSONDecoder().raw_decode(html.split("const editExamples=", 1)[1])
        room, booking, mixed = clips
        self.assertAlmostEqual(booking["offset"] - room["duration"] / 1000, 120)
        self.assertIn("Hall B", booking["summary"])
        for clip in clips:
            self.assertEqual(set(clip), {"starts", "duration", "offset", "title", "summary", "decisions", "todos"})
            times = clip["starts"]
            self.assertEqual(times, sorted(set(times)))
            self.assertTrue(0 <= times[0] < times[-1] < clip["duration"])
            for item in clip["todos"] + clip["decisions"]:
                self.assertLessEqual(item.keys(), {"text", "refs", "owner", "due"})
                self.assertTrue(1 <= min(item["refs"]) <= max(item["refs"]) <= len(times))
        cuts = mixed["starts"][1:]
        cut = cuts[len(cuts) // 2]
        self.assertEqual(cut, 19177)
        owners = {item["owner"]: mixed["starts"][min(item["refs"]) - 1] < cut for item in mixed["todos"]}
        self.assertEqual(owners, {"Nina": True, "Omar": False})

    def test_manual_merge_search_and_undo(self):
        self.check_flow("""
before=originals()
assert [e["id"] for e in scan()["items"]]==[b,a]
r=view(b)
assert r["cuts"]==[12000,30000,49000] and r["neighbors"][0]["gap"]==90
assert "raw secret" not in json.dumps(r)
assert "Confidential" not in json.dumps(r)
assert view(c)["error"]=="conflict"
assert apply(b,"merge",other=c)["error"]=="conflict"
assert not edits.path().exists()
result=apply(b,"merge",other=a)
k=result["focus"]
assert len(scan()["items"])==1
doc=open_note(k)
assert doc["duration"]==120 and doc["items"][0]["text"]=="Original Atlas · Original Venue"
assert {x["part"] for x in doc["items"][1:]}=={1,2}
assert all(t["id"]==k for t in scan("todos","results")["items"])
assert open_note(a)["error"]=="disabled"
assert scan("quotes")["items"]==[]
assert not any(term in edits.path().read_text() for term in ("raw secret","Atlas","Venue","Nora","Monday"))
assert (edits.path().stat().st_mode & 0o077)==0
assert 60000 in view(k)["cuts"]
assert apply(k,"undo")["saved"]
assert [x["id"] for x in scan()["items"]]==[b,a]
assert before==originals() and p.PAUSE.exists()
""")

    def test_split_rejoin_and_citation_integrity(self):
        self.check_flow("""
old=originals()
assert apply(a,"split",atMs=29999)["error"]=="invalid_boundary"
assert apply(a,"split",atMs=30000)["saved"]
items=scan()["items"]
assert len(items)==3
late,early=[x["id"] for x in items if x["id"]!=b]
assert open_note(early)["duration"]==30
assert open_note(late)["duration"]==30
assert "catering" not in str(open_note(early))
assert "badges" not in str(open_note(late))
assert any(x.get("review") for x in open_note(early)["items"])
assert not view(early)["neighbors"][-1]["canSuggest"]
assert "raw secret" not in str(open_note(late))
assert len(scan("todos")["items"])==2
assert {x["id"] for x in scan("decisions","catering")["items"]}=={late,b}
joined=apply(early,"merge",other=late)["focus"]
assert open_note(joined)["items"][0]["text"]=="Original Atlas"
assert apply(joined,"undo")["saved"]
assert apply(early,"undo")["saved"]
assert [x["id"] for x in scan()["items"]]==[b,a]
assert originals()==old
""")

    def test_split_never_indexes_an_unrelated_parent_title(self):
        self.check_flow("""
key=make(8,200000,"Orchid",title="Badges and Catering")
enroll(key,"notes")
apply(key,"split",atMs=30000)
late,early=(x["id"] for x in scan()["items"][:2])
assert "badges" not in str(open_note(late)).lower()
assert "catering" not in str(open_note(early)).lower()
assert "Check seats" not in open_note(early)["items"][0]["text"]
for word,match,wrong in [("badges",early,late),("catering",late,early)]:
    ids={r["id"] for r in scan("all",word)["items"]}
    assert match in ids and wrong not in ids
    assert all(word not in e["title"].lower() for e in open_note(wrong)["items"])
assert view(late)["sources"][0]["title"]=="Badges and Catering"
assert apply(early,"undo")["focus"]==key
assert open_note(key)["items"][0]["title"]=="Badges and Catering"
""")

    def test_conflicts_and_withdrawal(self):
        self.check_flow("""
stale=dict(op="boundary_apply",base=policy()["sha"],revision=view(a)["revision"],action="merge",id=a,other=b,confirmed=True)
try:
    vault.handle(dict(stale,confirmed=False))
    raise AssertionError("missing confirmation accepted")
except ValueError:
    pass
k=vault.handle(stale)["focus"]
assert vault.handle(stale)["error"]=="conflict"
assert len(edits.journal()["steps"])==1
enroll(a,"off")
assert not edits.journal()["steps"]
assert open_note(k)["error"]=="disabled"
assert vault.handle(stale)["error"]=="conflict"
assert "Atlas" not in str(scan()) and "Atlas" not in str(view(b))
enroll(a,"text")
assert len(scan()["items"])==2
enroll(b,"notes")
k=apply(b,"merge",other=a)["focus"]
assert not scan("quotes")["items"]
enroll(b,"text")
assert len(scan("quotes")["items"])==8
assert "raw secret" not in str(view(k))
enroll(a,"off")
assert len(scan("quotes")["items"])==4
""")

    def test_only_pocket_can_review_and_model_cannot_write(self):
        self.check_flow("""
r=view(b)
q=dict(op="boundary_suggest",base=policy()["sha"],revision=r["revision"],id=b,other=a)
def reply(body,model=ai.LLM):
    return {"model":model,"choices":[{"finish_reason":"stop","message":{"content":json.dumps(body)}}]}
with patch.object(ai,"ready") as ready,patch.object(ai,"request") as send:
    send.return_value=reply({"result":"continuation"})
    assert vault.handle(q)["suggested"] is True
    ready.assert_called_once_with(ai.LLM)
    req=json.loads(send.call_args.args[1])
    assert req["model"]==ai.LLM and req["temperature"]==0 and "raw secret" not in str(req)
    assert "Atlas" in str(req) and "Venue" in str(req) and "Confidential" not in str(req)
    send.return_value=reply({"result":"separate"})
    assert vault.handle(q)["suggested"] is False
    for bad in (reply({"result":"continuation","other":c}),reply({"result":"continuation"},"different"),{}):
        send.return_value=bad
        assert vault.handle(q)["error"]=="model_unavailable"
    send.side_effect=TimeoutError()
    assert vault.handle(q)["error"]=="model_unavailable"
    enroll(c,"notes")
    assert vault.handle(dict(q,base=policy()["sha"],revision=view(b)["revision"],other=c))["error"]=="ineligible"
    assert not edits.path().exists()
    assert apply(b,"merge",other=a)["saved"]
""")

    def test_index_invalidation_and_refresh(self):
        self.check_flow("""
if __import__('importlib.util').util.find_spec("numpy") is None:
    # Pruning and access checks do not require numpy.
    with mi.index(True) as cx:
        with cx:
            cx.executemany("INSERT INTO meetings VALUES(?,?,?)",[(k,r["manifest"],0) for k,r in mi.eligible(db,policy()).items()])
else:
    def fake(inputs):
        return [[1.0]+[0.0]*767 for s in inputs]
    def refresh():
        return mi.refresh(db,policy(),{"op":"memory_refresh","revision":mi.status(db,policy())["revision"]},vault,fake)
    assert refresh()["memory"]["ready"]==2
assert mi.status(db,policy())["ready"]==2
k=apply(b,"merge",other=a)["focus"]
assert mi.status(db,policy())["pending"]==1 and mi.status(db,policy())["ready"]==0
assert scan(indexed=True)["items"][0]["id"]==k
assert change(dict(op="ask",indexed=True,kind="all",period="all",query="budget",desk=True))["reason"]=="incomplete"
if "refresh" in globals():
    assert refresh()["memory"]["ready"]==1
    assert scan(indexed=True)["items"][0]["id"]==k
    assert scan("decisions","Atlas",True)["items"][0]["id"]==k
enroll(a,"off")
assert mi.status(db,policy())["ready"]==0
assert "Atlas" not in str(scan(indexed=True))
""")

    def test_time_hints_no_background_inference_and_deep_paging(self):
        self.check_flow("""
assert vault.handle(dict(op="privacy_status"))["paused"]
with patch.object(ai,"ready",side_effect=AssertionError("no inference on open")) as ready:
    assert open_note(b)["items"][0]["nearbyGap"]==90
    ready.assert_not_called()
    for j in range(31):
        enroll(make(j+4,110000+j*1000,"Other"),"notes")
    assert "nearbyGap" not in open_note("m0000000000000004-0000000000")["items"][0]
m=apply(b,"merge",other=a)
assert m["offset"]==30
q=dict(op="search",period="all",kind="overview",query="",desk=True,offset=m["offset"])
assert change(q)["items"][-1]["id"]==m["focus"]
u=apply(m["focus"],"undo")
assert u["offset"]==30 and u["focus"]==b
assert vault.handle(dict(op="privacy_status"))["paused"]
""")

    def test_explicit_close_and_new_meeting_override_shared_subject(self):
        self.check_flow("""
assert edits.distinct_sessions("The panel closed the session.", "They began a separate interview.")
assert edits.distinct_sessions("The panel closed the interview.", "We began a new interview.")
assert not edits.distinct_sessions("We concluded the meeting.", "Opening the remaining slide deck.")
assert not edits.distinct_sessions("A brief interruption.", "They started a new call to finish the review.")
rev=view(b)["revision"]
with patch.object(edits,"preview",side_effect=[{"title":"Panel","summary":"They closed the interview."},
                                              {"title":"Panel","summary":"The panel started the next interview."}]), patch.object(edits,"compare") as model:
    r=change(dict(op="boundary_suggest",id=b,other=a,revision=rev))
    assert not r["suggested"] and r["reason"]=="separate_sessions"
    model.assert_not_called()
assert apply(b,"merge",other=a)["saved"]
""")

    def test_manual_edit_or_revocation_can_supersede_inference(self):
        self.check_flow("""
def request():
    return change(dict(op="boundary_suggest",id=b,other=a,revision=view(b)["revision"]))
def correct(*args):
    assert apply(b,"split",atMs=30000)["saved"]
    return True
with patch.object(edits,"compare",side_effect=correct):
    assert request()=={"error":"conflict"}
first=scan()["items"][0]["id"]
assert apply(first,"undo")["saved"]
def revoke(*args):
    assert enroll(a,"off")["selected"]==1
    return True
with patch.object(edits,"compare",side_effect=revoke):
    assert request()=={"error":"conflict"}
assert "Atlas" not in str(scan())
assert p.PAUSE.is_file()
""")

    def test_untrusted_journal_never_prevents_revocation(self):
        self.check_flow("""
k=apply(b,"merge",other=a)["focus"]
before=edits.path().read_bytes()
core.atom(edits.path(),{"digest":"invalid","serial":"invalid","steps":[]})
try:
    scan()
    raise AssertionError("corrupt edits were loaded")
except ValueError:
    pass
assert enroll(a,"off")["selected"]==1
core.atom(edits.path(),before)
assert open_note(k)["error"]=="disabled"
assert all(item["id"]==b for item in scan()["items"])
assert p.PAUSE.is_file()
""")

    def test_ten_minute_window_and_no_rejoining_a_manual_cut(self):
        self.check_flow("""
d=make(4,100810,"After short pause")
enroll(d,"notes")
assert view(d)["neighbors"][0]["gap"]==600 and view(d)["neighbors"][0]["canSuggest"]
e=make(5,101471,"Later discussion")
enroll(e,"notes")
assert view(e)["neighbors"][0]["gap"]==601 and not view(e)["neighbors"][0]["canSuggest"]
result=apply(d,"split",atMs=30000)
items=scan()["items"]
left,right=items[2]["id"],items[1]["id"]
assert change(dict(op="boundary_suggest",id=left,revision=view(left)["revision"],other=right))["error"]=="ineligible"
assert apply(right,"undo")["focus"]==d
""")

    def test_corruption_fails_closed(self):
        self.check_flow("""
orig=originals()
core.atom(core.AUDIO/b/"minutes.json",dict(title="Do not load"))
try:
    view(a)
    raise AssertionError("tampering was ignored")
except ValueError:
    pass
assert not edits.path().exists()
""")
