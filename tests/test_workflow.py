"""Offline tests. Run with python3 -B -m unittest discover -s tests -v."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
import everrec
import ship


def checkout(folder):
    src = folder / "pocket"
    src.mkdir(mode=0o700)
    for name in everrec.POCKET:
        shutil.copyfile(BASE / "src" / name, src / name)
    (src / "source-name").write_text("synthetic-input")
    return src


def run(src, code):
    args = "import sys;sys.path.insert(0," + repr(str(src)) + ")\n" + code
    return subprocess.check_output([sys.executable, "-IB", "-c", args], cwd=src, text=True)


class Release(unittest.TestCase):
    def setUp(self):
        space = tempfile.TemporaryDirectory()
        self.addCleanup(space.cleanup)
        self.home = Path(space.name)
        self.src = checkout(self.home)

    def test_all_entry_points_compile(self):
        for item in (BASE / "src").glob("*.py"):
            compile(item.read_bytes(), item.name, "exec")
        compile(everrec.BOOTSTRAP, "setup", "exec")
        self.assertFalse(
            set(everrec.POCKET) & {"source-name", "token", "store", "device-policy.json"}
        )
        self.assertEqual(set(everrec.app_files()), set(everrec.DESKTOP) | {"studio.html"})

    def test_desktop_without_pairing(self):
        folder = self.home / "Resources"
        folder.mkdir()
        for f, raw in everrec.app_files().items():
            (folder / f).write_bytes(raw)

        def rpc(op):
            return json.loads(
                subprocess.check_output(
                    [sys.executable, "-IB", str(folder / "studio.py")],
                    env={**os.environ, "HOME": str(self.home)},
                    input=json.dumps({"op": op}).encode(),
                )
            )

        before = set(folder.iterdir())
        self.assertEqual(rpc("view_read")["language"], "en")
        self.assertEqual(len(rpc("library")["presets"]), 6)
        self.assertEqual(rpc("privacy_status"), {"error": "offline"})
        self.assertEqual(before, set(folder.iterdir()))

    def test_demo_has_only_synthetic_meetings(self):
        html = (BASE / "demo.html").read_text()
        data = json.JSONDecoder().raw_decode(html.split("sampleData=", 1)[1])[0]
        self.assertIn('"standalone":true', html)
        self.assertIn("connect-src 'none'", html)
        self.assertNotIn("getUserMedia", html)
        self.assertIn(f"const releaseVersion='{everrec.VERSION}';", html)
        self.assertNotIn("localStorage", html)
        self.assertNotIn("sessionStorage", html)
        self.assertEqual(len(data["notes"]), 13)
        for i, notes in enumerate(data["notes"], 1):
            self.assertEqual(notes[0]["id"], f"m{i:016x}-0000000000")
        self.assertIn("What was the Orchid launch budget?", data["runs"])

    def test_english_library(self):
        demo = (BASE / "demo.html").read_text()
        fixture = (BASE / "src" / "retrieval_demo.json").read_text()
        for content in (demo, fixture, (BASE / "src" / "Studio.swift").read_text()):
            self.assertNotRegex(content, r"[\u3400-\u9fff]")
        saved = json.loads(fixture)
        self.assertEqual(len(saved["questions"]), 27)
        self.assertEqual(len(saved["extra"]["questions"]), 15)
        self.assertIn('lang="en"', demo)
        self.assertNotIn('"zh"', demo)

    def test_safe_alias(self):
        self.assertIn("StrictHostKeyChecking=yes", ship.connection("pocket"))
        for invalid in ("-F", "-oProxyCommand", "room one", "pocket;cmd", "@host", ""):
            with self.assertRaises(ValueError):
                ship.connection(invalid)

    def test_no_accidental_recording(self):
        with patch("subprocess.run", side_effect=AssertionError("Unexpected process")):
            for args in (
                ["start", "30"],
                ["resume"],
                ["start", "0", "--consent"],
                ["start", "1441", "--consent"],
            ):
                with self.assertRaises(ValueError):
                    everrec.main(args)

    def test_window_never_renews_and_requires_indicator(self):
        run(
            self.src,
            """
import core,live,time
from unittest.mock import patch
assert live.window()==("paused",0)
assert not live.panel()
now=time.time()
with patch.object(live,"boot",return_value="a"),patch.object(live,"uptime",return_value=42):
    core.atom(live.PLAN,dict(start=now,end=now+40,boot="a",limit_boot=50))
    assert live.window()==("armed",8)
    live.control("pause")
    assert live.window()[0]=="paused"
    with patch.object(live,"boot",return_value="b"):
        assert live.window()==("expired",0)
    with patch.object(live,"uptime",return_value=55):
        assert live.window()==("expired",0)
    core.atom(live.PLAN,dict(start=now,end=now+86401,boot="a",limit_boot=90000))
    assert live.window()[0]=="fault"
""",
        )

    def test_templates_are_pinned(self):
        run(
            self.src,
            """
import core,brief
core.init().close()
original=brief.pin(core.ROOT)
saved=brief.policy(dict(op="publish",template=brief.PRESETS[1],sha=brief.digest(brief.PRESETS[1]),version=0,base=original["sha"]))
assert saved["active"]["version"]==1 and saved["previous"]==original
assert brief.pin(core.ROOT)==original
assert brief.policy(dict(op="publish",version=0,base=original["sha"]))=={"error":"conflict"}
""",
        )

    def test_access_and_policy_guards(self):
        run(
            self.src,
            """
import core,privacy,vault
core.init().close()
( core.ROOT/"live" ).mkdir()
p=vault.handle(dict(op="privacy_status"))
assert p["settings"]["kb"]=="off" and p["settings"]["share"]=="notes"
assert not p["indexEnabled"] and p["selected"]==0
assert vault.handle(dict(op="ask",base=p["sha"]))=={"error":"disabled"}
cfg=dict(p["settings"],share="device")
q=dict(op="privacy_apply",settings=cfg,draft=privacy.fingerprint(cfg),base=p["sha"])
assert vault.handle(q)=={"error":"pause_first"}
core.atom(privacy.PAUSE,{})
assert vault.handle(q)["settings"]==cfg
assert vault.handle(q)=={"error":"conflict"}
core.atom(core.APP/".privacy-required","required")
privacy.CONFIG.unlink()
assert privacy.permitted()==0
""",
        )

    def test_notes_only_interruption_and_ack(self):
        # Use both real transfer endpoints over local pipes. No network or microphone.
        run(
            self.src,
            """
import hashlib,json,time,core,privacy
db=core.init()
job="m0123456789abcdef-0000000000"
d=core.AUDIO/job
d.mkdir()
privacy.seal(d)
core.atom(d/"meeting.wav",b"synthetic bytes")
h=core.sha(d/"meeting.wav")
core.atom(d/"capture.json",dict(id=job,samples=16000,seconds=1,created=time.time(),source="a"*32,start_sample=0,sha256=h,mode="pipe"))
core.add(db,d)
for name in ("transcript.json","transcript.txt","timing.json"):
    core.atom(d/name,"private fixture")
core.atom(d/"minutes.json",dict(title="Demo"))
core.atom(d/"minutes.md","[Audio](meeting.wav) · [Transcript](transcript.txt)\\nExample notes")
core.atom(d/"manifest.json",{k:core.sha(d/k) for k in core.ARTIFACTS})
with db:
    db.execute("update meetings set done=?,state='ready',manifest=?",(time.time(),core.sha(d/"manifest.json")))
db.close()
""",
        )
        import sync

        dest = self.home / "inbox"
        dest.mkdir()

        def local(action):
            return [sys.executable, "-IB", str(self.src / "outbox.py"), action]

        with patch.object(sync, "command", side_effect=local), patch.object(sync, "DEST", dest):
            (desc,) = sync.rpc("list")
            self.assertEqual(desc["mode"], "notes")
            self.assertEqual(
                set(desc["sizes"]), {"capture.json", "minutes.json", "minutes.md", "manifest.json"}
            )
            with self.assertRaises(InterruptedError):
                sync.receive(desc, cut=60)
            self.assertEqual(sync.poll(no_ack=True)[0]["resumed"], 60)
            self.assertEqual(sync.poll()[0]["received"], 0)
            self.assertEqual(sync.rpc("list"), [])
            note = dest / desc["key"] / "minutes.md"
            self.assertNotIn("meeting.wav", note.read_text())
            note.write_text("Changed")
            with self.assertRaises(ValueError):
                sync.verify(note.parent, desc)

    def test_cannot_expand_scope_after_recording(self):
        run(
            self.src,
            """
import core,privacy
core.init().close()
d=core.AUDIO/"m0123456789abcdef-0000000000"
d.mkdir()
privacy.seal(d)
wide=privacy.revision(2,dict(privacy.DEFAULT,share="full"),{})
assert privacy.share(d,wide)=="notes"
narrow=privacy.revision(3,dict(privacy.DEFAULT,share="device"),{})
assert privacy.share(d,narrow)=="device"
""",
        )


if __name__ == "__main__":
    unittest.main()
