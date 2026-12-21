"""Offline checks for the evidence, recheck and evaluation paths. No personal media or device."""
import argparse
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'trainer'))
import trainer as t


def answer(act="titjob", contact="between_breasts", **kw):
    return json.dumps(dict({"act": act, "contacts": [contact] * 4, "changed": False, "confidence": .99}, **kw))


class VisionTests(unittest.TestCase):
    def parse(self, text):
        return t.parse_vlm(text, t.DEFAULT_LABELS, 4)

    def test_invalid(self):
        for text in ["{}", "refusal", '{"act":"titjob",', '{"act":"handjob","act":"titjob"}',
                     answer("not titjob"), answer("titjob or handjob"), answer("job"), answer(None),
                     answer(confidence=True), answer(confidence=2), answer(confidence=float("nan")),
                     answer(contacts=["between_breasts"]), answer(contacts=[{}] * 4), answer(changed="false")]:
            result = self.parse(text)
            self.assertEqual(result["act"], "unknown")
            self.assertTrue(result["invalid"])

    def test_contact_and_change(self):
        for text in [answer(contact="hand"), answer(changed=True), answer(contact="unclear"),
                     answer(contacts=["between_breasts"] * 3 + ["hand"]),
                     answer(contacts=["between_breasts"] * 2 + ["unclear"] * 2)]:
            reply = self.parse(text)
            self.assertEqual(reply["act"], "unknown")
            self.assertFalse(t.unusable_window(t.label_window({}, reply, None)))
        for label, kind in t.CONTACTS.items():
            text = answer(label.replace("_", "-").upper(), kind)
            self.assertEqual(self.parse("```json\n" + text + "\n```")["act"], label)

    def test_verify(self):
        a = argparse.Namespace(frames=4, width=640)
        for second, result in [("hand", "unknown"), ("between_breasts", "titjob")]:
            with patch.object(t, "grab_frame", side_effect=lambda v, x, w: str(x).encode()) as grab, \
                 patch.object(t, "visual_request", side_effect=[answer(), answer(contact=second)]) as ask:
                got = t.query_window(a, "test", 1, 6, None, t.DEFAULT_LABELS)
                self.assertEqual(got["act"], result)
                self.assertEqual(len({x.args[1] for x in grab.call_args_list}), 8)
                self.assertNotIn("titjob", ask.call_args_list[1].args[1])
                self.assertNotIn("Script context", ask.call_args_list[1].args[1])
        with patch.object(t, "grab_frame", return_value=b"fake"), \
             patch.object(t, "visual_request", return_value=answer(confidence=.79)) as ask:
            self.assertEqual(t.query_window(a, "test", 0, 5, None, t.DEFAULT_LABELS)["act"], "unknown")
            self.assertEqual(ask.call_count, 1)

    def test_manual(self):
        old = self.parse(answer("handjob", "hand", movement="stale"))
        new = t.label_window({}, old, {"act": "titjob"})
        self.assertEqual(new["notes"], "")
        self.assertFalse(t.legacy_risk(new))
        self.assertTrue(t.legacy_risk({"source": "vlm", "act": "titjob"}))

    def test_metrics(self):
        scores = t.score_predictions([("titjob", "titjob"), ("titjob", "unknown"),
                                     ("handjob", "titjob"), ("handjob", "handjob")])
        self.assertEqual(scores["coverage"], .75)
        self.assertEqual(scores["accuracy"], .5)
        self.assertEqual(scores["by_label"]["titjob"]["precision"], .5)
        self.assertEqual(scores["by_label"]["titjob"]["recall"], .5)
        self.assertEqual(scores["confusions"]["handjob -> titjob"], 1)

    def test_cache_and_benchmark(self):
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()):
            video = Path(temp, "clip.mp4")
            video.touch()
            script = HERE / "fixtures" / "clip.funscript"
            args = argparse.Namespace(cache=temp, labels=None, labels_csv=None, window=10, frames=4, width=640,
                                      model="first", vlm_url="http://localhost:1234/v1", vlm_notes=False,
                                      recheck=True, training=temp, per_label=2, report=str(Path(temp, "scores.json")))
            def run():
                with patch.object(t, "query_window", side_effect=lambda *args: self.parse(answer("handjob", "hand"))) as ask:
                    t.analyze(args, str(video), str(script))
                return [(c.args[2], c.args[3]) for c in ask.call_args_list]
            self.assertTrue(run())
            self.assertEqual(run(), [])
            args.model = "second"
            self.assertTrue(run())
            args.window = 5
            points = run()
            self.assertGreater(len(points), 8)
            s, e = points[0]
            Path(temp, "clip.labels.csv").write_text(f"start,end,act,notes\n{s+2},{e},titjob,checked\n")
            calls = run()
            self.assertIn((s, s + 2), calls)
            self.assertNotIn((s + 2, e), calls)
            saved = Path(temp, "clip.analysis.json")
            before = saved.read_bytes()
            with patch.object(t, "self_test", return_value=None), \
                 patch.object(t, "query_window", return_value=self.parse(answer("handjob", "hand"))) as ask:
                t.benchmark(args)
                self.assertEqual(ask.call_count, 1)
                self.assertEqual(args.hints, {})
            self.assertEqual(before, saved.read_bytes())
            report = json.loads(Path(args.report).read_text())
            self.assertEqual(report["confusions"], {"titjob -> handjob": 1})
            self.assertNotIn("clip.mp4", str(report))

    def test_no_bad_strokes(self):
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()):
            args = argparse.Namespace(analyses=[temp], out=str(Path(temp, "lib.json")), min_confidence=.5,
                                      max_motifs=10, ignore=None, summary_url="", taste=None)
            rows = []
            for i, act in enumerate(["titjob", "handjob", "unknown"]):
                start = i * 5
                rows.append(dict(start=start, end=start+5, source="vlm", act=act, confidence=.95, notes="",
                                 strokes=[[start*1000+j*500, 20 if j%2 else 80] for j in range(10)]))
            saved = Path(temp, "clip.analysis.json")
            saved.write_text(json.dumps(dict(source_id="clip", windows=rows)))
            t.build(args)
            lib = json.loads(Path(args.out).read_text())
            self.assertEqual(set(lib["acts"]), {"handjob"})
            motif = lib["acts"]["handjob"]["motifs"][0]
            self.assertEqual(motif["id"], "clip@5000")
            self.assertLessEqual(sum(dt for dt, _ in motif["strokes"]), 5000)
            rows[1]["act"] = "unknown"
            saved.write_text(json.dumps(dict(source_id="clip", windows=rows)))
            with self.assertRaises(SystemExit):
                t.build(args)
            self.assertEqual(lib, json.loads(Path(args.out).read_text()))


if __name__ == "__main__":
    unittest.main()
