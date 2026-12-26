"""No user cache, live models, network shares or hardware. Run inside the trainer environment."""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

os.environ["OPENBLAS_NUM_THREADS"] = "2"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "trainer"))
import visual
from trainer_refine import window

import trainer as t

try:
    import numpy as np
except ImportError:
    np = None
else:
    import personal as p

A, B = "custom_a", "custom_b"


class Review(unittest.TestCase):
    def test_separate_recovered_windows(self):
        saved = [window(i * 3, A, A, False) for i in range(5)]
        for i in (1, 2, 3):
            saved[i]["vlm"]["retry_model"] = "selected"
        saved[3].update(act="unknown")
        saved[3]["vlm"]["act"] = "unknown"
        rows = t.review_segments(saved)
        self.assertEqual([w["start"] for w in rows if t.recovered(w)], [3, 6])
        self.assertFalse(t.recovered(dict(saved[1], source="manual")))
        self.assertFalse(t.recovered(dict(saved[1], confidence=0.3)))

    def test_windows_client_abort(self):
        with tempfile.TemporaryDirectory() as d, t.ReviewServer(d, d) as server:
            handler = server.httpd.RequestHandlerClass
            req = object.__new__(handler)
            req.send_response = lambda *a: None
            req.send_header = lambda *a: None

            def abort(*args):
                raise ConnectionAbortedError(10053, "closed")

            req.end_headers = abort
            req.send(200, {})
            req.headers = {}
            req.media(__file__)
            req.end_headers = lambda: None
            req.wfile = type("Writer", (), {"write": abort})()
            req.media(__file__)


@unittest.skipUnless(np is not None, "Run with NumPy installed in .hybrid for model tests")
class Personal(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cache = self.root / "handy_cache"
        self.memory = visual.Memory(self.cache, "fixture")
        self.out = self.root / "motion_library.personal.json"

    def add(self, name, rows, signs=None, fp=None):
        path = self.cache / (name + ".analysis.json")
        path.write_text(
            json.dumps(
                dict(
                    video=name + ".mp4",
                    fingerprint=fp or name,
                    visual_id=name,
                    windows=rows,
                    source_id="fixture",
                )
            )
        )
        for w, x in zip(rows, signs or []):
            self.memory.store(name, w["start"], w["end"], x)
        return path

    def build(self, **kwargs):
        with redirect_stdout(io.StringIO()), patch.object(t, "chat", side_effect=AssertionError):
            return p.run(t, self.cache, self.out, self.memory, lambda *a: None, **kwargs)

    def train(self, n=4, shared=False):
        for i in range(n):
            rows = [window(j * 12, A if j % 2 else B, B) for j in range(16)]
            self.add(
                "private" + str(i),
                rows,
                [0 if j % 2 else visual.MASK for j in range(16)],
                "copy" if shared else None,
            )

    def test_cross_video_and_audit(self):
        self.train()
        rows = [window(i * 3, "unknown", "unknown", False) for i in range(4)]
        rows[1]["vlm"]["reason"] = "activity changes"
        rows[2] = window(6, B, B, False)
        rows[3] = window(9, B, A)
        target = self.add("target", rows, [0, 0, 0, visual.MASK])
        original = target.read_bytes()
        report = self.build()
        self.assertIn(A, report["eligible"])
        self.assertEqual(report["counts"]["filled"], 1)
        self.assertEqual(report["counts"]["replaced"], 1)
        self.assertEqual(report["reasons"]["activity_change"], 1)
        self.assertEqual(report["audit"]["lost"], 0)
        self.assertGreater(report["audit"]["gained"], 0)
        self.assertEqual(target.read_bytes(), original)
        exported = json.loads(self.out.read_bytes())["refinement"]
        for private in ("private0", "target", "decisions", "queue", "videos"):
            self.assertNotIn(private, str(exported))
        hints = t.review_hints(self.cache, "target")
        self.assertTrue(hints[0, 3]["accepted"])
        target.write_bytes(original + b" ")
        self.assertEqual(t.review_hints(self.cache, "target"), {})

    def test_contradictory_source_veto(self):
        self.train()
        self.add("opposite", [window(0, B, A)], [0])
        result = self.build()
        self.assertEqual(result["labels"][A]["hits"], 32)
        self.assertEqual(result["labels"][A]["blocks"], 33)
        self.assertNotIn(A, result["eligible"])

    def test_aliases_and_same_clip_suggestions(self):
        self.train(shared=True)
        rows = [window(0, A, B), window(3, "unknown", "unknown", False)]
        self.add("myclip", rows, [0, 0], "copy")
        report = self.build()
        self.assertEqual(report["sources"], 1)
        self.assertFalse(report["eligible"])
        self.assertFalse(report["decisions"])
        self.assertEqual(report["counts"]["conflicting_checks"], 1)
        self.assertEqual(t.review_hints(self.cache, "myclip")[3, 6]["origin"], "same video")

    def test_single_label_refresh_and_uncheck(self):
        rows = [window(0, A, B), window(3, "unknown", "unknown", False)]
        self.add("target", rows, [0, 0])
        report = self.build()
        self.assertEqual(report["examples"], 1)
        self.assertEqual(t.review_hints(self.cache, "target")[3, 6]["candidate"], A)
        before = self.out.read_bytes()
        t.save_review(str(self.cache), "target", [])
        prev = self.root / "preview.json"
        with patch.object(t, "resolve_media", side_effect=AssertionError):
            report = p.run(t, self.cache, prev, self.memory, lambda *a: None, preview=True)
        self.assertEqual(report["examples"], 0)
        self.assertEqual(self.out.read_bytes(), before)
        self.assertFalse(any(h["candidate"] for h in json.loads(prev.read_text())["videos"]["target"]))

    def test_no_visual_or_stale_checks(self):
        rows = [window(0, A, B), window(3, "unknown", "unknown", False)]
        rows[0]["vlm"].update(vision_key=None, contacts=["hand"] * 4)
        self.add("target", rows)
        report = self.build()
        self.assertEqual(report["examples"], 0)
        self.assertFalse(report["decisions"])
        self.assertEqual(report["counts"]["missing_checks"], 1)

    def test_dense_cache_and_order(self):
        z = np.random.default_rng(0).normal(size=(4, 2048)).astype(np.float32)
        x = p.pool(z)
        reverse = p.pool(z[::-1])
        np.testing.assert_allclose(x[: p.D], reverse[: p.D], atol=0.001)
        np.testing.assert_allclose(x[p.D :], -reverse[p.D :], atol=0.001)
        self.assertIsNone(p.pool(z[:3]))
        self.assertIsNone(p.pool(z * np.nan))
        self.add("target", [window(0, A, B), window(3, "unknown", "unknown", False)])
        with patch.object(t, "resolve_media", return_value=("fixture", "ok")):
            report = self.build(extract=lambda v, w: x)
            self.assertEqual(report["counts"]["extracted"], 2)
        with patch.object(t, "resolve_media", side_effect=AssertionError):
            again = self.build(extract=lambda v, w: None)
            self.assertEqual(again["features"], {"dense": 1})
            self.assertEqual(again["counts"]["extracted"], 0)
        self.assertEqual(self.memory.features("target"), {})

    def test_independent_gap_rule(self):
        from trainer_adaptive import gap_rows

        rows = gap_rows()
        self.add("gap", rows, [0, 1, 2])
        result = self.build()
        self.assertEqual(result["counts"]["bridged"], 1)
        self.assertEqual(result["counts"]["filled"], 1)
        self.assertEqual(result["audit"]["tested"], 0)

    def test_sequence_break(self):
        rows = [window(0, A, B), window(3, A, B)]
        rows[0]["vlm"]["contacts"] = ["hand"] * 4

        def second():
            return list(p.inputs(t, rows, {(300, 600): 0}, {}))[1][1]

        x = second()
        rows[0]["act"] = "something_else"
        np.testing.assert_array_equal(x, second())
        rows[0]["vlm"]["changed"] = True
        self.assertFalse(np.array_equal(x, second()))

    def test_subtype_and_conflicts(self):
        w = window(0, "unknown", "unknown", False)
        for label in ["titjob", "blowjob", "deepthroat", "cowgirl", "reverse_cowgirl", "doggy"]:
            self.assertIn(
                p.reason(t, w, "dense", (label, 1.0, 1.0), {}, "unknown"),
                ["chest_unverified", "depth_unconfirmed", "position_unconfirmed"],
            )
        self.assertEqual(p.reason(t, w, "evidence", (A, 1.0, 1.0), {}, "unknown"), "no_frame_descriptor")
        self.assertEqual(
            p.reason(
                t, w, "compact", (A, 1.0, 1.0), {A: dict(eligible=True, margin=0.12, replace_from=[])}, B
            ),
            "unvalidated_correction_pair",
        )


if __name__ == "__main__":
    unittest.main()
