"""Regression tests on generated time series and frozen mock image embeddings only."""

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

import trainer_learning26 as base
from trainer_refine import window
from trainer_learning26 import np, release26, t, visual, ROOT

if np is not None:
    import learning26 as m
    import recovery27 as recovery
    import personal

D = "deepthroat"


def partial(start, manual=True):
    w = window(start, D if manual else "unknown", "unknown", manual)
    w["vlm"].update(frame_count=4, contacts=["mouth"]*4, invalid=False,
        candidate="blowjob", reason="isolated or mixed depth evidence, split or check this interval",
        hybrid=dict(winner="bj", bj_support=4, depth={"strong":True},
                    observations=["near_base","hidden"], times=[start+.2,start+.8]))
    return w


class Upgrade(unittest.TestCase):
    def test_overlay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/"Handy Trainer"
            old = ["handy_cache/"+n for n in ("a.labels.csv", "a.analysis.json","a.review.csv","active-026",
                "personal-026.json","personal-review-026.json","preview-026.library","benchmark-026.json",
                "acts.json","visual.sqlite3")]
            old += ["motion_library.personal-026.json",".hybrid/device.txt",".hybrid/models/head.pt",
                    ".hybrid/venv/Scripts/python.exe","handy-profile.json"]
            for name in old:
                p = root/name
                p.parent.mkdir(parents=True,exist_ok=True)
                p.write_text(name)
            with ZipFile(ROOT/"dist/handy-adaptive-trainer.zip") as z:
                self.assertIsNone(z.testzip())
                z.extractall(tmp)
            for name in old:
                self.assertEqual((root/name).read_text(),name)
            self.assertTrue((root/"trainer/recovery27.py").is_file())


@unittest.skipUnless(np is not None, "Needs NumPy")
class Recovery(unittest.TestCase):
    setUp = base.Learning.setUp
    save = base.Learning.save
    stage = base.Learning.stage

    def test_validation_blocks(self):
        p = (D,.65,.82)
        cases = [(personal.Check(i%2,D,None,partial(i*12),"unknown","dense"),p) for i in range(10)]
        def qualified(rows):
            return m.calibrate(t,rows,"validated")[D]["validated"]["eligible"]
        self.assertTrue(qualified(cases))
        self.assertFalse(qualified(cases[:-1]+[cases[0]]))
        cases[-1][0].old = "blowjob"
        self.assertFalse(qualified(cases))
        cases[-1][0].old = "unknown"
        cases[-1][0].label = "blowjob"
        self.assertFalse(qualified(cases))
        cases[-1][0].label = D
        for s,_ in cases:
            s.source = 0
        self.assertFalse(qualified(cases))

    def test_vetoes(self):
        p = (D,.7,.8)
        rules = {D:dict(validated=dict(eligible=True))}
        def result(w, kind="dense", old="unknown"):
            return m.decide(t,w,kind,p,rules,old,"validated")[0]
        self.assertFalse(result(partial(0)))
        self.assertTrue(result(partial(0),"compact"))
        self.assertTrue(result(partial(0),old="blowjob"))
        for change in ({"invalid":True},{"changed":True},{"vision_key":None},{"personal_route":True},
                       {"reason":"focused view shows an action change"},{"contacts":["hand"]+["mouth"]*3},
                       {"second_read":{"changed":True}}):
            w=partial(0)
            w["vlm"].update(change)
            self.assertTrue(result(w))
            self.assertFalse(recovery.clean(t,w,"dense",p))
        for change in ({"observations":["near_base","partial"]},{"times":[.1,.1]},
                       {"times":[.1,5]},{"observations":["other","hidden"]},{"winner":"handjob"}):
            w=partial(0)
            w["vlm"]["hybrid"].update(change)
            self.assertTrue(result(w))
            self.assertFalse(recovery.clean(t,w,"dense",p))
        w=partial(0)
        w["vlm"]["hybrid"]["depth"]["strong"]=False
        self.assertTrue(result(w))
        w=partial(0)
        w["strokes"]=[]
        self.assertTrue(result(w))

    def test_chest_evidence(self):
        w=partial(0)
        p=("titjob",.7,.85)
        w["vlm"].update(candidate="titjob",contacts=["between_breasts"]*4,hybrid=dict(winner="titjob"))
        self.assertFalse(recovery.supported(t,w,"dense",p))
        w["vlm"]["verification"]=["hand"]*4
        self.assertFalse(recovery.clean(t,w,"dense",p,True))
        w["vlm"]["verification"]=["between_breasts"]*4
        self.assertTrue(recovery.supported(t,w,"dense",p))

    def test_orientation(self):
        w=partial(0)
        w["vlm"].update(contacts=["pelvic"]*4,hybrid=dict(winner="cowgirl",
            observations=["astride_away","hidden"], times=[.5,1.5]))
        self.assertTrue(recovery.supported(t,w,"dense",("reverse_cowgirl",.6,.8)))
        self.assertFalse(recovery.clean(t,w,"dense",("cowgirl",.6,.8)))

    def dataset(self,clear=False):
        for i in range(6):
            rows=[]
            for j in range(10):
                w=window(j*12,"custom_a","custom_a") if j%2 else partial(j*12)
                if clear and j%2==0:
                    w["vlm"].update(act=D,reason="")
                    w["vlm"]["hybrid"]["observations"]=["near_base"]*2
                rows.append(w)
            self.save("source"+str(i),rows)
        rows=[partial(0,False),partial(12,False),partial(24,False),partial(36,False)]
        rows[1]["vlm"]["changed"]=True
        rows[2].update(act="custom_a",source="manual")
        rows[2]["vlm"]["act"]="custom_a"
        rows[3].update(act="blowjob")
        rows[3]["vlm"]["act"]="blowjob"
        path=self.save("partial",rows)
        t.write_labels_csv(str(self.cache/"partial.labels.csv"),[rows[2]])
        vector = np.full(personal.RICH,1/48,dtype="<f2")
        with patch.object(t,"resolve_media",return_value=("sample","ok")):
            before=self.stage(mode="supported",extract=lambda v,w:-vector if w["act"]=="custom_a" else vector)
        self.assertFalse(before["counts"]["filled"])
        return path

    def test_offline_export(self):
        path=self.dataset()
        saved={p:p.read_bytes() for p in self.cache.iterdir() if p.name.endswith((".csv",".analysis.json")) or "026" in p.name}
        with patch.object(t,"query_window",side_effect=AssertionError):
            r=self.stage(mode="validated")
        self.assertEqual(r["counts"]["filled"],1)
        self.assertEqual(r["routes"],{"validated":1})
        self.assertEqual(r["counts"]["replaced"],0)
        self.assertEqual(r["audit"]["comparison"]["v26"]["filled"],0)
        self.assertEqual(r["audit"]["comparison"]["v27"],dict(filled=30,errors=0))
        self.assertEqual(r["decisions"][0]["start"],0)
        (self.cache/"active-027").touch()
        self.assertTrue(t.review_hints(self.cache,"partial")[0,3]["accepted"])
        dest=self.root/"motion_library.personal-027.json"
        release26.publish(t,self.cache,dest,None,r["digest"],"027")
        self.assertIn(D,json.loads(dest.read_bytes())["acts"])
        for f,b in saved.items():
            self.assertEqual(f.read_bytes(),b)
        with self.assertRaises(ValueError):
            release26.publish(t,self.cache,dest,None,r["digest"],"027")
        r=self.stage(mode="validated")
        path.write_bytes(path.read_bytes()+b" ")
        with self.assertRaises(ValueError):
            release26.publish(t,self.cache,dest,None,r["digest"],"027")

    def test_verification_veto_and_sampling(self):
        args=SimpleNamespace(cache=str(self.cache))
        v=recovery.Verifier(t,args,lambda *a: None,Counter())
        path=self.save("guard",[partial(j*12) for j in range(17)])
        samples=[]
        for j in range(17):
            w=dict(partial(j*12), _video="guard.mp4", _recording="guard")
            samples.append((personal.Check(0, "blowjob" if not j else D,None,w,"unknown","dense"),(D,.8,.9)))
        rules={D:dict(eligible=True,margin=.25)}
        report={}
        v.prepare(samples,rules,{path:(0,"guard")},m.decide,report)
        with patch.object(v,"read",return_value="verified") as read:
            self.assertFalse(v.allowed(D,lambda:None))
            self.assertFalse(v.allowed(D,lambda:None))
            self.assertEqual(read.call_count,12)
        self.assertEqual(report["verification_checks"][D],dict(tested=12,errors=1,correct=11,unavailable=0))

    def test_shifted_frames_real_decision_code(self):
        fake = SimpleNamespace(version="fixture",score=lambda frames:[{"bj":.95,"other":.05}]*len(frames))
        args=SimpleNamespace(cache=str(self.cache),training=None,model="mock",no_system=False,
                             frames=4,width=640,specialist=fake,vlm_url="local",device="cpu")
        video=self.root/"stub.mp4"
        video.touch()
        v=recovery.Verifier(t,args,lambda *a:None,Counter())
        w=partial(0,False)
        data=dict(visual_id="stub",video=str(video),windows=[w])
        times=[]
        def frames(_,sample,width):
            times.append(sample)
            return [b"mock"]*len(sample)
        def answer(args,prompt,frames):
            if "observations" in prompt:
                return json.dumps(dict(changed=False,observations=["near_base"]*len(frames)))
            return json.dumps(dict(act="blowjob",confidence=.92,contacts=["mouth"]*4,changed=False))
        with patch.object(t,"resolve_media",return_value=(str(video),"ok")),patch.object(t,"grab_many",frames),patch.object(t,"visual_request",answer):
            self.assertEqual(v.read(data,w,D),"verified")
            self.assertEqual(v.read(data,w,"blowjob"),"not_confirmed")
            self.assertEqual(len(times),2)
            self.assertTrue(set(times[0]).isdisjoint({.375,1.125,1.875,2.625}))
        self.assertEqual(w["act"],"unknown")

    def test_verify_and_resume(self):
        self.dataset(clear=True)
        before=self.stage(mode="validated")
        self.assertEqual(before["counts"]["candidates"],1)
        self.assertFalse(before["counts"]["filled"])
        args=SimpleNamespace(cache=str(self.cache),training=None,model="fake",no_system=False,
                             frames=4,width=640,specialist=SimpleNamespace(version="test"),vlm_url="local")
        video=self.root/"mock.mp4"
        video.touch()
        answer=partial(0)["vlm"]
        answer.update(act=D,reason="",confidence=.89)
        answer["hybrid"].update(observations=["near_base"]*2)
        with patch.object(t,"resolve_media",return_value=(str(video),"ok")),patch.object(t,"query_window",return_value=answer) as query:
            for key in ("fresh_reads","reused_reads"):
                r=self.stage(mode="verify",verify_args=args)
                self.assertEqual(r["counts"][key],1)
                self.assertEqual(r["routes"],{"verified":1})
                self.assertEqual(query.call_count,1)
            args.model="other"
            query.return_value=dict(answer,act="blowjob")
            denied=self.stage(mode="verify",verify_args=args)
            self.assertEqual(query.call_count,2)
            self.assertFalse(denied["counts"]["filled"])
            self.assertEqual(denied["verification"]["not_confirmed"],1)


if __name__=="__main__":
    unittest.main()
