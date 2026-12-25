"""Offline regression tests for speaker grouping and review prompts."""

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import inference as ai
import minutes
import note_checks
import support
import voice_groups as groups


def source():
    return [
        dict(id=4, start=7.28, end=7.52, text="Mike will"),
        dict(id=5, start=7.52, end=9.12, text="order the badges by Tuesday."),
    ]


def example():
    return dict(
        todos=[dict(owner="Mike", text="Order the badges", due="Tuesday", refs=[4, 5])],
        decisions=[],
    )


class Review(unittest.TestCase):
    def test_conflicting_name_only(self):
        alt = [(6.89, 9.07, "Mark will order the badges by Tuesday.")]
        t = note_checks.check_notes(example(), source(), alt)["todos"][0]
        self.assertIsNone(t["owner"])
        self.assertEqual(t["checks"], ["conflict"])
        self.assertEqual(t["text"], "Order the badges")
        self.assertEqual(t["due"], "Tuesday")
        self.assertEqual(t["refs"], [4, 5])
        self.assertNotIn("Mark", json.dumps(t))
        self.assertEqual(note_checks.message(t), "Check owner")
        self.assertEqual(
            support.extract("Who will order the badges?", [t], lambda *_: self.fail()),
            {"reason": "insufficient"},
        )

    def test_missing_or_unrelated_alternative(self):
        for a, b, text in [
            (21, 23, "Mark will order the badges by Tuesday."),
            (7, 9, "Mark will order the lunch by Tuesday."),
            (7, 9, "Mark will order the badges by Monday."),
            (7, 9, "Mike will order the badges by Tuesday."),
            (7, 9, "We will order the badges by Tuesday."),
            (7, 9, ""),
        ]:
            with self.subTest(text=text):
                self.assertEqual(
                    note_checks.check_notes(example(), source(), [(a, b, text)]),
                    example(),
                )

    def test_missing_owner_and_day(self):
        n = example()
        n["todos"][0].update(text="Mike will order badges on Tuesday.")
        n["decisions"].append(dict(text="Set aside $2,500.", refs=[4]))
        note_checks.check_notes(n, [dict(id=4, text="Order the badges.")])
        t = n["todos"][0]
        self.assertIsNone(t["owner"])
        self.assertIsNone(t["due"])
        self.assertEqual(t["checks"], ["owner", "deadline"])
        self.assertNotIn("Mike", t["text"])
        self.assertNotIn("Tuesday", t["text"])
        self.assertEqual(n["decisions"][0]["checks"], ["amount"])
        self.assertEqual(note_checks.money("$2,500"), note_checks.money("$2500"))

    def test_no_automatic_start_or_remote_fallback(self):
        with patch.object(ai, "request", return_value={"models": []}) as send:
            self.assertIsNone(ai.witness(b""))
            send.assert_called_once_with("/api/v1/models/npu/status")
        with patch.object(ai, "request") as send:
            with self.assertRaises(ValueError):
                ai._recognition(b"", "unknown")
            send.assert_not_called()

    def test_invalid_response_rejected(self):
        result = dict(
            is_final=True,
            metadata={"model_info": {"id": "moss_transcribe_diarize"}},
            channel={"alternatives": [{"segments": [dict(start=0, end=42, text="x")]}]},
        )
        status = {"models": [{"model_id": ai.MOSS, "status": "running"}]}
        with patch.object(ai, "request", side_effect=[status, result]) as send:
            with self.assertRaisesRegex(ValueError, "bad_segments"):
                ai.witness(bytes(32000))
            self.assertEqual(
                send.call_args.args[0], "/v1/asr/recognize?model=" + ai.MOSS
            )

    def test_only_cited_block_and_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            with wave.open(str(d / "meeting.wav"), "wb") as f:
                f.setparams((1, 2, 16000, 0, "NONE", ""))
                f.writeframes(bytes(160000) + b"\1\0" * 80000)
            (d / "transcript.json").write_text(
                json.dumps({"chunks": [dict(offset=o, seconds=5) for o in [0, 5]]})
            )
            alt = ([(1.89, 4.07, "Mark will order the badges by Tuesday.")], 2)
            for outcome, state in [
                (alt, "checked"),
                (None, "not_running"),
                (TimeoutError(), "unavailable"),
            ]:
                n = example()
                with patch.object(ai, "witness", side_effect=[outcome]) as call:
                    minutes.check_actions(d, n, source())
                    call.assert_called_once_with(b"\1\0" * 80000)
                self.assertEqual(n["cross_check"]["state"], state)
                self.assertEqual(
                    n["todos"][0]["owner"], None if outcome == alt else "Mike"
                )
            with patch.object(ai, "witness") as call:
                minutes.check_actions(d, dict(todos=[]), source())
                call.assert_not_called()
            self.assertEqual(
                sorted(p.name for p in d.iterdir()), ["meeting.wav", "transcript.json"]
            )

    def test_marker_contains_only_a_time(self):
        src = [dict(id=1, start=9.12, end=11.6, text="We took the train to Denver.")]
        alt = [(9.12, 11.59, "David will deliver the samples on Thursday.")]
        self.assertEqual(note_checks.possible_gaps(example(), src, alt), [9.12])
        self.assertEqual(note_checks.possible_gaps(example(), src, alt + alt), [9.12])
        alt2 = [(9.12, 11.59, "David will deliver the samples.")]
        self.assertEqual(note_checks.possible_gaps(example(), src, alt2), [])
        self.assertEqual(note_checks.possible_gaps(example(), [], alt), [])
        src[0]["text"] = "We will deliver the samples on Thursday."
        self.assertEqual(note_checks.possible_gaps(example(), src, alt), [])
        src[0]["text"] = "Train travel."
        self.assertEqual(
            note_checks.possible_gaps(
                dict(todos=[dict(text="Deliver the samples")]), src, alt
            ),
            [],
        )

    def test_edited_note_marks_the_right_audio(self):
        import boundaries

        row = dict(
            parts=[("a", 1, 0, 0, 8000), ("b", 2, 0, 4000, 12000)],
            sources={"a": "a", "b": "b"},
        )

        def files(k):
            return lambda name: dict(
                title="Trip",
                summary="By train.",
                audio_checks_ms=(
                    [0, 7200, 8000] if k == "a" else [1000, 4000, 9200, 15000]
                ),
            )

        view = boundaries.document(row, "minutes.json", files)
        self.assertEqual(view["audio_checks_ms"], [0, 7200, 8000, 13200])
        self.assertEqual(view["todos"], [])
        self.assertNotIn("David", json.dumps(view))

    def test_english_demo(self):
        html = (ROOT / "demo.html").read_text()
        for text in [
            "'#review'",
            "'#overlap'",
            "Check audio",
            "Check an owner",
            "Synthetic test",
            "No audio is included.",
            "Two local transcripts name different people.",
            "connect-src 'none'",
        ]:
            self.assertIn(text, html)


class Labels(unittest.TestCase):
    def test_source_ids_and_word_times(self):
        q = dict(
            transcript="First word",
            words=[
                dict(word="First", speaker=2, start=0, end=1),
                dict(word="word", speaker=2, start=1.4, end=2.5),
            ],
        )
        original = copy.deepcopy(q)
        before = ai.rows(q, 3, "B2-")
        self.assertEqual(before[0]["speaker"], "B2-S2")
        for labels, tag in [([0, 0], "V1"), ([0, 1], "Unknown")]:
            display = ai.rows(
                q, 3, "B2-", dict(words=[dict(speaker=n) for n in labels])
            )
            self.assertEqual(display, [dict(before[0], speaker=tag)])
        self.assertEqual(q, original)

    def test_silence_or_missing_numpy(self):
        session = groups.Session()
        self.assertIsNone(session.apply(b"", dict(words=[])))
        with patch.object(groups, "np", None):
            self.assertIsNone(session.apply(b"abc", dict(words=[{}])))
        self.assertIsNone(session.apply(b"", dict(words=[dict(speaker=0)] * 50)))

    @unittest.skipIf(groups.np is None, "Requires Pocket's NumPy")
    def test_no_extra_identities_across_jobs(self):
        np = groups.np
        q = {
            "words": [
                dict(speaker=n % 2, start=n * 1.6, end=n * 1.6 + 1.2) for n in range(4)
            ]
        }
        original = copy.deepcopy(q)
        a, b = np.array([0.0]), np.array([1.5])
        pcm = bytes(32000 * 7)
        session = groups.Session()
        self.assertIsNone(session.apply(pcm, q))

        def ids(s, features):
            with patch.object(groups, "_features", side_effect=features):
                return [w["speaker"] for w in s.apply(pcm, q)["words"]]

        self.assertEqual(ids(session, [a, b] * 2), [0, 1, 0, 1])
        self.assertEqual(ids(session, [b, a] * 2), [1, 0, 1, 0])
        self.assertIsNone(session.apply(b"", dict(words=[])))
        self.assertEqual(ids(session, [b, a] * 2), [2, 3, 2, 3])
        self.assertEqual(ids(groups.Session(), [b, a] * 2), [0, 1, 0, 1])
        self.assertEqual(q, original)
        self.assertEqual(groups._links([(a, 1), (a + 0.02, 2)], [(a, []), (b, [])]), {})
