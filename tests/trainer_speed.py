"""Regression checks for the desktop pipeline. No model download or external server."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"trainer"))
import desktop as ui
import trainer as t


class Performance(unittest.TestCase):
    def test_sample_equivalence(self):
        with tempfile.TemporaryDirectory() as folder:
            video = str(Path(folder)/"test clip.mp4")
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                            "testsrc2=size=320x180:rate=30:duration=5", "-pix_fmt", "yuv420p", video], check=True)
            for times in ([.375, 1.125, 1.875, 2.625], [.41, .68, 1.40, 1.82]):
                reference = [t.grab_frame(video, x, 320) for x in times]
                self.assertTrue(all(reference))
                with patch.object(t, "grab_frame", side_effect=AssertionError("expected one batch")):
                    self.assertEqual(t.grab_many(video, times, 320), reference)

    def test_failure_falls_back_in_order(self):
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"broken")), \
                patch.object(t, "grab_frame", side_effect=lambda v, x, w: x):
            for times in ([1, 1.25, 1.5], [2, 2], [3, 1]):
                self.assertEqual(t.grab_many("clip", times, 640), times)

    def test_independent_cpu_work_overlaps(self):
        requested, scored = threading.Event(), threading.Event()

        def score(frames):
            self.assertTrue(requested.wait(3), "HTTP call did not start")
            scored.set()
            return [{"bj": .01, "not_sex": .97} for _ in frames]

        def reply(*args):
            requested.set()
            self.assertTrue(scored.wait(3), "CPU classifier did not start")
            return dict(act="other", confidence=.97)

        args = argparse.Namespace(frames=4, width=640, device="cpu",
                                  specialist=argparse.Namespace(score=score, version="test"))
        with patch.object(t, "grab_many", return_value=[b"test"]*4), patch.object(t, "vlm_query", side_effect=reply):
            self.assertEqual(t.query_window(args, "clip", 0, 3, None, t.DEFAULT_LABELS)["act"], "other")

    def test_progress_is_per_video_and_accounts_for_cached_timings(self):
        clock = [0.]
        with patch.object(ui, "emit") as report, patch.object(ui.time, "monotonic", side_effect=lambda: clock[0]):
            p = ui.VideoProgress(1, 500, "a.mp4")
            bounds = t.slice_bounds(0, 1404.28, 3)
            self.assertEqual(len(bounds), 468)
            for i in range(4):
                p.begin(i+1, len(bounds), *bounds[i], 1404.28)
                clock[0] += 8 if i else .01
                p.complete(i > 0)
            p.begin(5, 468, *bounds[4], 1404.28)
            p.stage("Reading frames")
            info = report.call_args.kwargs["video"]
            # One cache hit and three new intervals. ETA projects wall time across the actual mix.
            self.assertEqual((info["done"], info["analyzed"], info["extra"]), (4, 3, 0))
            self.assertEqual(info["seconds"], 6.0)
            self.assertEqual(info["eta"], round(464 * (3 * 8 + .01) / 4))
            for i in range(5, 26):
                p.begin(i, 468, *bounds[i-1], 1404.28)
                clock[0] += 8
                p.complete(True)
            p.begin(26, 468, *bounds[25], 1404.28)
            p.stage("Reading frames")
            info = report.call_args.kwargs["video"]
            self.assertEqual((info["seconds"], info["eta"]), (8, (468-25)*8))
            p.begin(468, 468, *bounds[-1], 1404.28)
            p.complete(False)
            self.assertEqual(report.call_args.args[1], 100)
            self.assertEqual(report.call_args.kwargs["video"]["at"], "23:24.28")
            p = ui.VideoProgress(2, 500, "b.mp4")
            p.begin(1, 10, 0, 3, 30)
            p.stage("Reading frames")
            self.assertIn("Video 2 of 500", report.call_args.args[0])
            self.assertIsNone(report.call_args.kwargs["video"]["eta"])

    def test_fast_classifier_cache_separation(self):
        class Fixture:
            version = "original"
            mirror = True
            def __init__(self, device):
                pass

        a = argparse.Namespace(device="cpu", frames=4, width=640, window=3, vlm_url="test", hybrid=True,
                               model="fixture", acts={}, hints={})
        with patch("specialist.Classifier", Fixture):
            t.load_specialist(a)
            key = t.vision_key(a, __file__)
            self.assertTrue(a.specialist.mirror)
            a.fast = True
            t.load_specialist(a)
            self.assertFalse(a.specialist.mirror)
            self.assertNotEqual(t.vision_key(a, __file__), key)


if __name__ == "__main__":
    unittest.main()
