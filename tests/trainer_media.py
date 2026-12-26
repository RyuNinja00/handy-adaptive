import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "trainer"))
import trainer as t
import visual


def make_script(path: Path, n: int = 12):
    actions = [{"at": i * 500, "pos": (i % 2) * 80} for i in range(n)]
    path.write_text(json.dumps({"actions": actions}), encoding="utf-8")
    return t.fingerprint(t.extrema(t.load_funscript(str(path))))


class MediaResolutionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_old_id_survives_move_and_new_signature_survives_touch(self):
        original = self.root/"old.mp4"
        original.write_bytes(b"0123456789")
        fp = make_script(original.with_suffix(".funscript"))
        saved = dict(video=str(original), visual_id=visual.media_id(original), fingerprint=fp)
        folder = self.root/"new"
        folder.mkdir()
        video = original.rename(folder/original.name)
        original.with_suffix(".funscript").rename(folder/"old.mp4.funscript")
        self.assertEqual(t.resolve_media(saved, folder), (str(video), "ok"))
        signed = dict(saved, media_signature=t.media_signature(video))
        os.utime(video, (1000,1000))
        self.assertEqual(t.resolve_media(saved, folder), (None, "changed"))
        self.assertEqual(t.resolve_media(signed, folder), (str(video), "ok"))
        video.write_bytes(b"9876543210")
        os.utime(video, (1000,1000))
        self.assertEqual(t.resolve_media(signed, folder), (None, "changed"))

    def test_root_collisions_parallel_scripts_and_shared_index(self):
        from unittest.mock import patch
        (self.root/"x.mp4").write_bytes(b"x")
        fp = make_script(self.root/"x.funscript")
        saved = dict(video=str(self.root/"gone"/"x.mp4"), fingerprint=fp)
        folder = self.root/"second"
        folder.mkdir()
        (folder/"x.mp4").write_bytes(b"x")
        make_script(folder/"x.funscript")
        index = {}
        with patch.object(t.os, "walk", wraps=os.walk) as walk:
            for _ in range(3):
                self.assertEqual(t.resolve_media(saved,self.root,index),(None,"duplicate"))
            self.assertEqual(walk.call_count, 1)
        (folder/"x.mp4").unlink()
        make_script(self.root/"x.funscript", n=6)
        self.assertEqual(t.resolve_media(saved,self.root),(None,"mismatch"))
        (self.root/"x.funscript").unlink()
        self.assertEqual(t.resolve_media(saved,self.root),(str(self.root/"x.mp4"),"ok"))

    def test_direct_and_changed_visual_id(self):
        video = self.root / "sample.mp4"
        video.write_bytes(b"original-video-bytes")
        vid = visual.media_id(str(video))
        data = {"video": str(video), "visual_id": vid}

        path, status = t.resolve_media(data)
        self.assertEqual((path, status), (str(video), "ok"))

        # Replace file in place -> must report "changed", never silently bind
        video.write_bytes(b"replaced-video-bytes-different-length")
        path, status = t.resolve_media(data)
        self.assertEqual((path, status), (None, "changed"))
        self.assertIsNone(t.find_video(data, str(self.root)))

    def test_nested_move_and_duplicate_detection(self):
        sub1 = self.root / "sub1"
        sub1.mkdir()
        v1 = sub1 / "clip.mp4"
        v1.write_bytes(b"clip-data")
        fp = make_script(sub1 / "clip.funscript")
        data = {"video": str(self.root / "gone" / "clip.mp4"), "fingerprint": fp}

        path, status = t.resolve_media(data, str(self.root), {})
        self.assertEqual((path, status), (str(v1), "ok"))

        # Add a duplicate matching copy in another subfolder -> "duplicate"
        sub2 = self.root / "sub2"
        sub2.mkdir()
        v2 = sub2 / "clip.mp4"
        v2.write_bytes(b"clip-data")
        make_script(sub2 / "clip.funscript")
        path, status = t.resolve_media(data, str(self.root), {})
        self.assertEqual((path, status), (None, "duplicate"))

    def test_switch_folder_before_retry_or_review(self):
        import desktop
        from types import SimpleNamespace
        ui = SimpleNamespace(server=SimpleNamespace(training_dir="old",listing={"root":"old"}))
        missing = self.root/"disconnected"
        with self.assertRaises(ValueError):
            desktop.Desktop.dispatch(ui,dict(action="review-folder",folder=str(missing)))
        self.assertIsNone(ui.server.training_dir)
        self.assertEqual(ui.server.listing,{})
        desktop.Desktop.dispatch(ui,dict(action="review-folder",folder=str(self.root)))
        self.assertEqual(ui.server.training_dir,str(self.root))

    def test_inaccessible_vs_missing(self):
        # Missing parent directory with no accessible folder -> inaccessible
        data = {"video": str(self.root / "unmounted_drive" / "clip.mp4")}
        path, status = t.resolve_media(data)
        self.assertEqual((path, status), (None, "inaccessible"))

        # Non-existent training folder -> inaccessible
        path, status = t.resolve_media(data, str(self.root / "disconnected"))
        self.assertEqual((path, status), (None, "inaccessible"))

        # Accessible folder with no matching file -> missing
        path, status = t.resolve_media(data, str(self.root))
        self.assertEqual((path, status), (None, "missing"))

    def test_retry_unknowns_reports_changed_and_duplicate(self):
        cache = self.root / "cache"
        cache.mkdir()
        video = self.root / "clip.mp4"
        video.write_bytes(b"first-version")
        vid = visual.media_id(str(video))
        analysis = {
            "video": str(video),
            "visual_id": vid,
            "window": 4.0,
            "windows": [],
        }
        (cache / "clip.analysis.json").write_text(json.dumps(analysis), encoding="utf-8")

        video.write_bytes(b"second-version-replaced")
        args = type("Args", (), {"cache": str(cache), "training": str(self.root)})()
        with self.assertRaisesRegex(ValueError, "saved video changed"):
            t.retry_unknowns(args, "clip")


if __name__ == "__main__":
    unittest.main()
