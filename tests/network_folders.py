"""Windows network paths and directory access. Uses temporary data only."""
import contextlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

root = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "trainer"))
import desktop as ui
import trainer as t


class FolderTests(unittest.TestCase):
    def test_unc_paths(self):
        root = "\\\\nas\\Media\\"
        for value in ("//nas/Media", r"\\nas\Media", r'"\\nas\Media"', "//nas/Media/", "//nas/Media/test/.."):
            self.assertEqual(t.windows_folder(value), root)
        self.assertEqual(t.windows_folder("//nas/Media/A B"), root + "A B")
        self.assertEqual(t.windows_folder("Z:/Videos"), r"Z:\Videos")
        self.assertEqual(t.windows_folder("Z:/"), "Z:\\")
        self.assertEqual(t.windows_folder(r"\\?\UNC\nas\Media"), "\\\\?\\UNC\\nas\\Media\\")
        for value in ("//nas", "Z:Videos", "/Media", ""):
            with self.assertRaises(ValueError):
                t.windows_folder(value)

    def test_share_root_listing(self):
        # Reproduce a share root that refuses attribute queries but permits listing.
        path = t.windows_folder("//nas/Media")
        listing = contextlib.nullcontext(iter([]))
        with patch.object(os.path, "isdir", return_value=False), patch.object(os, "scandir", return_value=listing) as ls:
            self.assertEqual(t.check_folder(path), path)
            ls.assert_called_once_with(path)

    def test_windows_errors(self):
        for code, hint in ((53, "network folder"), (67, "network folder"), (5, "Access denied"),
                           (1326, "Access denied"), (267, "instead of a file")):
            err = OSError("test failure")
            err.winerror = code
            with patch.object(os, "scandir", side_effect=err):
                with self.assertRaisesRegex(ValueError, hint):
                    t.check_folder(r"\\nas\Media")

    def test_check_and_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "test folder"
            folder.mkdir()
            with patch.object(ui, "CACHE", Path(tmp)/"cache"):
                app = ui.Desktop()
                reply = app.dispatch(dict(action="check-folder", folder=folder.as_posix()))
                self.assertEqual(reply["folder"], str(folder))
                with self.assertRaisesRegex(ValueError, "no matching pairs"):
                    ui.scan(str(folder), False, lambda: False)
                child = folder / "nested folder"
                child.mkdir()
                video, script = child / "demo.mp4", child / "demo.funscript"
                video.touch()
                script.write_text(json.dumps(dict(actions=[dict(at=i*500, pos=i%2*80) for i in range(8)])))
                with patch.object(os.path, "isdir", return_value=False):
                    todo, done, skipped = ui.scan(str(folder), False, lambda: False)
                self.assertEqual((todo, done, skipped), ([(str(video), str(script))], 0, []))
                self.assertFalse(ui.CACHE.exists())
                with self.assertRaises(t.StopRequested):
                    ui.scan(str(folder), False, lambda: True)


if __name__ == "__main__":
    unittest.main()
