"""Hybrid routing, priority labels, alignment, review and paired evaluation. No downloads."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "trainer"))
import trainer as t
import hybrid as h

DEEP = [(0, 91), (600, 7), (1200, 90), (2010, 5), (3000, 70)]
ONE = [(0, 90), (650, 6), (1100, 32), (1800, 8), (3000, 90)]
HOLD = [(0, 95), (700, 15), (1150, 12), (1540, 14), (3000, 90)]


class FakeClassifier:
    version = "simulated"
    label = "bj"

    def score(self, frames):
        return [{**dict.fromkeys(h.FAMILIES, .02), self.label: .94} for _ in frames]


def main_reply(act, count=4):
    return json.dumps({"act": act, "contacts": [t.CONTACTS[act]] * count,
                       "confidence": .93, "changed": False, "movement": "first-pass description"})


def ask(primary, expert, focused, points=DEEP, changed=False):
    model = FakeClassifier()
    model.label = expert
    a = argparse.Namespace(specialist=model, frames=4, width=640, motion_points=points)
    def response(args, prompt, frames):
        if "Ordered frames" in prompt:
            return main_reply(primary)
        assert "Script context" not in prompt and "deepthroat" not in prompt
        return json.dumps({"observations": [focused] * len(frames) if isinstance(focused, str) else focused,
                           "changed": changed})
    with patch.object(t, "grab_frame", side_effect=lambda v, x, w: str(x).encode()), \
            patch.object(t, "visual_request", side_effect=response), contextlib.redirect_stdout(io.StringIO()):
        return t.query_window(a, "clip", 0, 3, None, t.DEFAULT_LABELS)


class Hybrid(unittest.TestCase):
    def test_deep_promoted_at_two_low_points(self):
        result = ask("blowjob", "bj", "near_base")
        self.assertEqual(result["act"], "deepthroat")
        self.assertEqual(result["hybrid"]["times"], [.6, 2.01])
        self.assertEqual(result["notes"], "")
        self.assertEqual(ask("blowjob", "bj", "near_base", HOLD)["act"], "deepthroat")

    def test_no_motion_only_promotion(self):
        self.assertEqual(ask("blowjob", "bj", "partial")["act"], "blowjob")
        self.assertEqual(ask("deepthroat", "bj", "partial")["act"], "unknown")
        self.assertEqual(ask("deepthroat", "bj", "near_base", ONE)["act"], "unknown")
        self.assertEqual(ask("blowjob", "bj", ["near_base", "partial"])["act"], "oral_unspecified")
        self.assertEqual(ask("deepthroat", "bj", "hidden")["act"], "oral_unspecified")
        self.assertEqual(ask("deepthroat", "handjob", "near_base")["act"], "unknown")
        self.assertEqual(ask("deepthroat", "bj", "near_base", changed=True)["act"], "unknown")

    def test_separate_contact_and_depth(self):
        mixed = ["near_base", "hidden", "partial", "partial"]
        result = ask("blowjob", "bj", mixed, ONE, changed=True)
        self.assertEqual(result["act"], "oral_unspecified")
        self.assertEqual(result["notes"], "")
        self.assertEqual(result["hybrid"]["primary"], "blowjob")
        for obs in (["other"]*4, ["partial", "near_base", "other", "hidden"]):
            self.assertEqual(ask("blowjob", "bj", obs, ONE, changed=True)["act"], "unknown")
        self.assertEqual(ask("blowjob", "bj", "hidden", ONE, changed=True)["act"], "unknown")

    def test_recover_and_retry_only_unknowns(self):
        original = dict(act="unknown", candidate="blowjob", confidence=0, contacts=["mouth"]*4,
                        reason="focused view shows an action change", invalid=False, notes="",
                        hybrid=dict(primary="blowjob", primary_confidence=.91, winner="bj",
                                    observations=["near_base", "partial", "hidden", "partial"]))
        self.assertEqual(t.preserve_contact(original)["act"], "oral_unspecified")
        for override in [dict(invalid=True), dict(contacts=["mouth"]*3+["hand"]),
                         dict(hybrid={**original["hybrid"], "winner":"handjob"}),
                         dict(hybrid={**original["hybrid"], "primary_confidence":.4})]:
            self.assertEqual(t.preserve_contact({**original, **override})["act"], "unknown")
        with tempfile.TemporaryDirectory() as folder:
            v = Path(folder)/"fixture.mp4"
            v.touch()
            path = Path(folder)/"fixture.analysis.json"
            conflict = {**original, "hybrid":{**original["hybrid"], "observations":["other"]*4}}
            windows = []
            for i, answer in enumerate([original, conflict, conflict, original, original]):
                row = dict(start=i*3, end=(i+1)*3, strokes=[[i*3000+t,p] for t,p in DEEP])
                windows.append(t.label_window(row,answer,{"act":"doggy"} if i==3 else None))
            windows[4].update(act="handjob", confidence=.93, vlm={"act":"handjob"})
            data = dict(video=str(v), window=3, windows=windows, complete=True)
            path.write_text(json.dumps(data))
            self.assertEqual(t.review_list(folder, folder)[0]["recoverable"], 1)
            with patch.object(t, "query_window", side_effect=AssertionError("unexpected model call")):
                self.assertEqual(t.recover_saved(folder,"fixture"), 1)
                self.assertEqual(t.recover_saved(folder,"fixture"), 0)
            a = argparse.Namespace(cache=folder, model="test", vlm_url="local", frames=4, width=640, progress=Mock())
            with patch.object(t,"query_window",side_effect=[dict(act="blowjob", confidence=.92, notes=""),
                                                           t.StopRequested()]) as query:
                with self.assertRaises(t.StopRequested):
                    t.retry_unknowns(a,"fixture")
                self.assertEqual([c.args[2] for c in query.call_args_list], [3,6])
            with patch.object(t,"query_window",return_value=conflict) as query:
                self.assertEqual(t.retry_unknowns(a,"fixture"), (0,1))
                self.assertEqual(t.retry_unknowns(a,"fixture"), (0,0))
                self.assertEqual(query.call_count,1)
            after = json.loads(path.read_text())["windows"]
            self.assertEqual([w["act"] for w in after],["oral_unspecified","blowjob","unknown","doggy","handjob"])
            self.assertEqual(after[3:],windows[3:])
            self.assertEqual(json.loads(Path(str(path)+".before-retry").read_text()), data)

    def test_safe_broad_suggestions(self):
        a = dict(act="unknown", candidate="blowjob", vision_key="test", confidence=0,
                 reason="visual depth lacks repeated low points or a sustained low hold",
                 contacts=["mouth"]*4, hybrid=dict(winner="bj", observations=["near_base"]*4))
        row = dict(act="unknown", source="vlm", start=2, end=5, vlm=a)
        self.assertEqual(t.broad_suggestion(row)["kind"], "depth")
        for changes in [dict(vision_key=None), dict(invalid=True), dict(candidate="titjob"),
                        dict(hybrid={**a["hybrid"], "times":[1.5, 3]})]:
            self.assertIsNone(t.broad_suggestion({**row,"vlm":{**a,**changes}}))
        self.assertIsNone(t.broad_suggestion({**row,"source":"manual"}))
        a.update(reason="insufficient or conflicting frame evidence", contacts=["both","hand","mouth","both"])
        self.assertEqual(t.broad_suggestion(row)["kind"], "mixed")
        a.update(contacts=["hand","hand","mouth","both"])
        self.assertIsNone(t.broad_suggestion(row))
        a.update(candidate="intercourse", contacts=["pelvic"]*4,
                 reason="specialist suggests doggy, posture suggests missionary",
                 hybrid=dict(winner="doggy", observations=["front_supine"]*4))
        self.assertEqual(t.broad_suggestion(row)["label"],"intercourse")
        self.assertEqual(row["act"],"unknown")

    def test_review_preserves_bounds_and_prediction_identity(self):
        rows = [dict(start=0.3,end=3.3,act="unknown",source="vlm",confidence=0,
                     vlm=dict(vision_key="exact",act="unknown",notes="",confidence=0),
                     strokes=[[1100,10],[1900,70],[3100,20]]),
                dict(start=3.3,end=5.3,act="idle",source="auto",confidence=1,strokes=[[4270,80]])]
        data = dict(window=3,windows=rows)
        self.assertEqual(t.relabel(data,[])["windows"],rows)
        new = t.relabel(data,[dict(start=.3,end=3.3,act="handjob")])["windows"]
        self.assertEqual(new[0]["vlm"]["vision_key"],"exact")
        self.assertEqual(new[1],rows[1])
        split = t.relabel(data,[dict(start=.3,end=1.5,act="handjob")])["windows"]
        self.assertEqual([(w["start"],w["end"]) for w in split],[(.3,1.5),(1.5,3.3),(3.3,5.3)])
        self.assertIsNone(split[1]["vlm"])
        self.assertEqual(t.stored_ext(data),t.stored_ext(dict(windows=rows)))

    def test_clip_and_hold(self):
        clipped = t.motion_points([(0, 85), (1200, 4), (3600, 4), (4000, 85)], 1.5, 3)
        info = h.depth_samples(clipped, 1.5, 3, 4)
        self.assertTrue(info["hold"])
        self.assertTrue(all(1.5 < x < 3 for x in info["times"]))
        self.assertFalse(h.depth_samples(DEEP, 0, 1.8, 4)["strong"])
        self.assertFalse(h.depth_samples(ONE, 0, 3, 4)["strong"])

    def test_positions(self):
        for posture, act, group in [("astride_toward", "cowgirl", "cowgirl"),
                                    ("astride_away", "reverse_cowgirl", "cowgirl"),
                                    ("rear_supported", "doggy", "doggy")]:
            self.assertEqual(ask("intercourse", group, posture)["act"], act)
            self.assertEqual(ask(act, group, posture)["act"], act)
        self.assertEqual(ask("cowgirl", "cowgirl", "astride_away")["act"], "unknown")
        self.assertEqual(ask("doggy", "cowgirl", "rear_supported")["act"], "unknown")
        self.assertEqual(ask("doggy", "doggy", "face_down")["act"], "unknown")
        self.assertEqual(ask("reverse_cowgirl", "cowgirl", "hidden")["act"], "intercourse")
        self.assertEqual(ask("intercourse", "cowgirl", ["astride_toward"]*3 + ["astride_away"])["act"], "unknown")

    def test_priority_labels_reach_distinct_motion_entries(self):
        labels = ["blowjob", "deepthroat", "cowgirl", "reverse_cowgirl", "doggy"]
        expert = ["bj", "bj", "cowgirl", "cowgirl", "doggy"]
        focused = ["partial", "near_base", "astride_toward", "astride_away", "rear_supported"]
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            v = Path(folder, "demo.mp4")
            v.touch()
            script = v.with_suffix(".funscript")
            script.write_text(json.dumps({"actions": [
                {"at": i*300, "pos": 90 if i%2 == 0 else (7 if 10 <= i < 20 else 43)}
                for i in range(51)]}))
            model = FakeClassifier()
            args = argparse.Namespace(specialist=model, cache=folder, vlm_url="local", window=3, width=640,
                                      model="fake", frames=4, labels=None, labels_csv=None, vlm_notes=False,
                                      analyses=[folder], out=str(Path(folder, "library.json")), min_confidence=.5,
                                      max_motifs=10, ignore=None, summary_url="", taste=None)
            def scores(frames):
                model.label = expert[int(float(frames[0])) // 3]
                return FakeClassifier.score(model, frames)
            def reply(args, prompt, frames):
                i = int(float(frames[0])) // 3
                if "Ordered frames" in prompt:
                    return main_reply("blowjob" if i < 2 else "intercourse")
                return json.dumps({"changed": False, "observations": [focused[i]] * len(frames)})
            with patch.object(model, "score", side_effect=scores), patch.object(t, "visual_request", side_effect=reply), \
                 patch.object(t, "grab_frame", side_effect=lambda video, at, width: str(at).encode()):
                analysis = t.analyze(args, str(v), str(script))
            self.assertEqual([w["act"] for w in json.loads(Path(analysis).read_text())["windows"]], labels)
            t.build(args)
            entries = json.loads(Path(args.out).read_text())["acts"]
            self.assertEqual(set(entries), set(labels))
            self.assertLess(entries["deepthroat"]["bottom"]["mean"], entries["blowjob"]["bottom"]["mean"])
            for i, act in enumerate(labels):
                self.assertTrue(entries[act]["motifs"])
                for m in entries[act]["motifs"]:
                    start = int(m["id"].split("@")[1])
                    self.assertGreaterEqual(start, i * 3000)
                    self.assertLessEqual(start + sum(dt for dt, _ in m["strokes"]), (i+1)*3000)

    def test_malformed(self):
        self.assertTrue(ask("deepthroat", "bj", ["near_base"])["invalid"])
        self.assertTrue(ask("doggy", "doggy", "arbitrary")["invalid"])
        self.assertEqual(t.norm_label("deep throat", t.DEFAULT_LABELS), "deepthroat")
        self.assertEqual(t.norm_label("reverse cowgirl", t.DEFAULT_LABELS), "reverse_cowgirl")
        self.assertEqual(t.norm_label("not deep throat", t.DEFAULT_LABELS), "unknown")

    def test_ambiguous_specialist(self):
        r = h.summarize([{"bj":.8, "handjob":.81, "titjob":.05}]*4)
        self.assertIsNone(r["winner"])
        self.assertEqual(h.decide("titjob", r)[0], "unknown")
        self.assertEqual(h.decide("custom_label", r)[0], "custom_label")

    def test_review_and_paired_benchmark(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            f = Path(folder)
            v = f/"test.mp4"
            v.touch()
            points = DEEP
            pred = ask("blowjob", "bj", "near_base")
            row = t.label_window(dict(start=0, end=3, features=t.window_features(points, 0, 3000), strokes=points),
                                 pred, None)
            self.assertIn("2 low excursion", t.evidence_text(row))
            row["source"] = "manual"
            cache = f/"example.analysis.json"
            cache.write_text(json.dumps({"windows":[row], "video":str(v)}))
            before = cache.read_bytes()
            args = argparse.Namespace(hybrid=True, specialist=FakeClassifier(), cache=folder, training=folder,
                                      frames=4, width=640, model="x", per_label=10, report=str(f/"report.json"))
            with patch.object(t, "load_specialist"), patch.object(t, "self_test", return_value=None), \
                 patch.object(t, "query_window", return_value=pred):
                t.benchmark(args)
            report = json.loads(Path(args.report).read_text())
            self.assertEqual(report["first_pass"]["accuracy"], 0)
            self.assertEqual(report["accuracy"], 1)
            self.assertEqual(before, cache.read_bytes())
            self.assertEqual(args.motion_points, points)
            self.assertNotIn("test.mp4", str(report))


if __name__ == "__main__":
    unittest.main()
