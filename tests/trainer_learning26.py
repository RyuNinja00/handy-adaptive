"""Portable upgrade, calibration and publication regression tests. No private media."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

os.environ["OPENBLAS_NUM_THREADS"] = "2"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"trainer"))
import desktop
import release26
import trainer as t
import visual
from trainer_refine import window
try:
    import numpy as np
except ImportError:
    np = None
else:
    import learning26 as m
    import personal

A, B = "custom_a", "custom_b"


class Upgrade(unittest.TestCase):
    def test_overlay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/"Handy Trainer"
            keep = ["handy_cache/f.analysis.json","handy_cache/f.review.csv","handy_cache/acts.json",
                    "handy_cache/visual.sqlite3","handy_cache/personal-review.json","handy_cache/personal.json",
                    "motion_library.personal.json","handy-profile.json",".hybrid/device.txt",
                    ".hybrid/preferences.json",".hybrid/venv/Scripts/python.exe",".hybrid/models/head.pt"]
            for name in keep:
                path = root/name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(name.encode())
            with ZipFile(ROOT/"dist/handy-adaptive-trainer.zip") as archive:
                self.assertIsNone(archive.testzip())
                archive.extractall(tmp)
            self.assertTrue((root/"trainer/learning26.py").is_file())
            for name in keep:
                self.assertEqual((root/name).read_bytes(), name.encode())

    def test_switch_transaction(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(desktop.setup, "DEVICE", Path(tmp)/"device.txt"):
            desktop.setup.DEVICE.write_text("cuda")
            calls = []
            desktop.switch_runtime("cpu", lambda *args: calls.append(args))
            self.assertEqual(calls, [(desktop.setup.PY,desktop.setup.CHECK,"cpu")])
            def fail(*args):
                raise ValueError("missing runtime")
            with self.assertRaises(ValueError):
                desktop.switch_runtime("cuda", fail)
            self.assertEqual(desktop.setup.DEVICE.read_text(), "cpu")


@unittest.skipUnless(np is not None, "Requires trainer NumPy")
class Learning(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.cache = self.root/"handy_cache"
        self.mem = visual.Memory(self.cache, "fixture")
        self.dest = self.root/"motion_library.personal-026.json"

    def save(self, name, rows, fingerprint=None):
        f = self.cache/(name+".analysis.json")
        f.write_text(json.dumps(dict(video=name+".mp4", visual_id=name, fingerprint=fingerprint or name,
                                     source_id="fixture", windows=rows, complete=name!="partial")))
        for j,w in enumerate(rows):
            self.mem.store(name,w["start"],w["end"],visual.MASK if j%2 else 0)
        return f

    def train(self, n=16):
        for i in range(4):
            self.save("clip"+str(i), [window(j*12, B if j%2 else A, "unknown") for j in range(n)])

    def stage(self, **kw):
        with redirect_stdout(io.StringIO()), patch.object(t,"chat",side_effect=AssertionError):
            return m.run(t,self.cache,self.mem,lambda *args:None,**kw)

    def publish(self, r):
        return release26.publish(t,self.cache,self.dest,None,r["digest"])

    def test_preview_export_and_rollback(self):
        self.train()
        rows = [window(0,"unknown","unknown",False),window(3,B,A),window(6,"unknown","unknown",False)]
        rows[2]["vlm"]["changed"] = True
        self.save("partial",rows)
        prev = self.root/"motion_library.personal.json"
        prev.write_text("untouched")
        self.dest.write_bytes(b"previous")
        original = {f:f.read_bytes() for f in self.cache.glob("*.analysis.json")}
        r = self.stage()
        self.assertEqual(r["counts"]["filled"],1)
        self.assertEqual(r["counts"]["replaced"],0)
        self.assertEqual(r["decisions"][0]["label"],A)
        self.assertEqual(r["fixed"]["size"],65)
        self.assertEqual(r["audit"]["accepted_errors"],0)
        self.assertEqual(self.dest.read_bytes(),b"previous")
        saved = json.loads((self.cache/"personal-review-026.json").read_bytes())
        self.assertIn("activity_change",saved["videos"]["partial"][-1]["blockers"])
        self.assertEqual(len(saved["videos"]["partial"]),2)
        staged = (self.cache/"preview-026.library").read_bytes()
        self.publish(r)
        self.assertEqual(self.dest.read_bytes(),staged)
        self.assertEqual(Path(str(self.dest)+".previous").read_bytes(),b"previous")
        self.assertEqual(prev.read_text(),"untouched")
        self.assertNotIn("partial.analysis",self.dest.read_text())
        for f,b in original.items():
            self.assertEqual(f.read_bytes(),b)
        with self.assertRaises(ValueError):
            self.publish(r)

    def test_stale_and_fixed(self):
        self.train()
        a = self.stage()
        self.save("more",[window(2,A,A)])
        with self.assertRaises(ValueError):
            self.publish(a)
        b = self.stage()
        self.assertEqual(a["fixed"],b["fixed"])
        path = self.cache/"clip0.analysis.json"
        d = json.loads(path.read_bytes())
        d["windows"][0]["source"]="vlm"
        path.write_text(json.dumps(d))
        c = self.stage()
        self.assertIn("changed",c["fixed"]["status"])
        (self.cache/"preview-026.library").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.publish(c)
        self.assertFalse(self.dest.exists())

    def test_scaling(self):
        self.train(270)
        model = m.Personal26(t,self.mem,print,None,None,"strict",True)
        model.fit(sorted(self.cache.glob("*.analysis.json")))
        self.assertEqual(model.report["fitted"],1080)
        self.assertEqual(len(personal.Head(model.samples).samples),768)
        for s in model.samples:
            s.x = s.x[:8]
        self.assertEqual(m.Head(model.samples).predict(np.stack([s.x for s in model.samples[:2]]))[0][0],A)

    def test_duplicate_source_and_no_cross_video(self):
        for name in ("a","b"):
            self.save(name,[window(0,A,B),window(3,B,B)],"duplicate")
        result = self.stage()
        self.assertEqual(result["sources"],1)
        self.assertEqual(result["examples"],2)
        self.assertFalse(result["eligible"])
        self.assertEqual(result["offered"],0)

    def test_separate_corroboration(self):
        def sample(i):
            w = window(i*12,"handjob","unknown")
            w["vlm"].update(contacts=["hand","unclear","unclear"],hybrid=dict(winner="handjob"))
            return personal.Check(i%2,"handjob",None,w,"unknown","dense")
        p = ("handjob",.45,.9)
        rows = [(sample(i),p) for i in range(10)]
        rules = m.calibrate(t,rows)
        self.assertFalse(rules["handjob"]["eligible"])
        self.assertTrue(rules["handjob"]["recovery"]["eligible"])
        w = rows[0][0].row
        def decision(mode="supported",old="unknown"):
            return m.decide(t,w,"dense",p,rules,old,mode)
        self.assertEqual(decision(),([],"corroborated"))
        self.assertTrue(decision("strict")[0])
        self.assertTrue(decision(old=B)[0])
        rows[-1][0].label = B
        self.assertFalse(m.calibrate(t,rows)["handjob"]["recovery"]["eligible"])
        w["vlm"]["contacts"].append("mouth")
        self.assertIn("contradictory_contact",decision()[0])
        w["vlm"]["changed"]=True
        self.assertIn("activity_change",decision()[0])

    def test_sparse_export_requires_validation_and_clear_local_vote(self):
        def make(start, manual, label="handjob"):
            w=window(start,label if manual else "unknown","unknown",manual)
            if label=="handjob":
                w["vlm"].update(contacts=["hand","unclear","unclear"],hybrid=dict(winner="handjob"))
            return w
        for i in range(5):
            self.save("train"+str(i), [make(j*12,True,A if j%2 else "handjob") for j in range(12)])
        self.save("control",[make(0,False)])
        weak=np.ones(personal.RICH,dtype="<f2")/np.float16(48)
        def extract(video,w):
            return -weak if w["act"]==A else weak
        with patch.object(t,"resolve_media",return_value=("clip","ok")):
            first=self.stage(extract=extract)
        self.assertFalse(first["counts"]["filled"])
        next_run=self.stage(mode="supported")
        self.assertTrue(next_run["labels"]["handjob"]["recovery"]["eligible"])
        self.assertEqual(next_run["counts"]["filled"],1)
        self.assertEqual(next_run["decisions"][0]["reason"],"corroborated")
        self.publish(next_run)
        self.assertGreater(json.loads(self.dest.read_bytes())["acts"]["handjob"]["seconds"],
                           json.loads((self.cache/"control.analysis.json").read_bytes())["windows"][0]["end"])
        self.assertEqual(json.loads((self.cache/"control.analysis.json").read_bytes())["windows"][0]["act"],"unknown")

    def test_rollback_after_cancellation(self):
        self.train()
        self.stage()
        before = {path:path.read_bytes() for path in self.cache.glob("*026*") if path.is_file()}
        with patch.object(t.STOP,"check",return_value=True):
            with self.assertRaises(t.StopRequested):
                self.stage()
        for path,saved in before.items():
            self.assertEqual(path.read_bytes(),saved)

    def test_temporal_and_depth(self):
        rows=[window(i*3,A,"cowgirl") for i in range(3)]
        for w in rows:
            w["vlm"].update(contacts=["pelvic"]*4,hybrid=dict(winner="cowgirl",times=[w["start"]+.1,w["start"]+.5],
                                                              observations=["astride_toward"]*2))
        w=rows[1]
        w["vlm"]["hybrid"]["observations"][1]="hidden"
        p=("cowgirl",.51,.7)
        self.assertFalse(m.recovery(t,w,"dense",p))
        w["_neighbors"]=m.neighbors(t,rows,1)
        self.assertTrue(m.recovery(t,w,"dense",p))
        rows[0]["vlm"]["changed"]=True
        self.assertIsNone(m.neighbors(t,rows,1))
        w["vlm"]["hybrid"]["observations"][1]="astride_away"
        self.assertFalse(m.recovery(t,w,"dense",p))
        w["vlm"].update(contacts=["mouth"]*4,hybrid=dict(winner="bj"))
        w["_neighbors"]="deepthroat"
        self.assertFalse(m.recovery(t,w,"dense",("deepthroat",.8,.95)))

    def test_hints_and_reuse(self):
        self.save("a",[window(0,A,A),window(3,"unknown","unknown",False)])
        with patch.object(t,"resolve_media",return_value=("sample","ok")):
            self.stage(extract=lambda v,w:np.ones(personal.RICH,"<f2"))
        with patch.object(t,"resolve_media",side_effect=AssertionError):
            b=self.stage(extract=lambda v,w:None)
        self.assertEqual(b["features"]["dense"],1)
        (self.cache/"active-026").touch()
        hint=t.review_hints(self.cache,"a")[3,6]
        self.assertEqual(hint["candidate"],A)
        self.assertEqual(hint["proposed"],None)
        self.assertFalse(hint["accepted"])


if __name__=="__main__":
    unittest.main()
