"""Check cross-video generalization, source leakage, correction pairs, gaps and UI data."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"trainer"))
import adaptive
import trainer as t
import visual
import refine
import desktop
from trainer_refine import window, A, B


def sample_set():
    # Two views for A: a large cluster and a minority cluster far from the global prototype.
    for src in range(4):
        for j in range(24):
            yield (src,A,0 if j%3==0 else visual.MASK,"other_prediction",j*12)
        for j in range(12):
            yield (src,B,int("01"*1024,2),B,(j+24)*12)


def gap_rows():
    w=window(3,"unknown","unknown",False)
    w["vlm"].update(invalid=False,contacts=["hand"]*4,frame_count=4,
                    hybrid=dict(votes=["handjob"]*4,winner="handjob",scores={"handjob":.97}))
    return [window(0,"handjob",B),w,window(6,"handjob",B)]


class Adaptive(unittest.TestCase):
    def test_minority_cluster_and_near_rival(self):
        samples=list(sample_set())
        head=visual.Head([r[:4] for r in samples])
        self.assertIsNone(refine.vote(head,0))
        self.assertEqual(adaptive.Neighbors(samples).predict(0)["label"],A)
        self.assertIsNone(adaptive.Neighbors(samples+[(9,B,15,None,0)]).predict(0))
        self.assertIsNone(adaptive.Neighbors([r for r in samples if r[0]==0]).predict(0))

    def test_only_validated_error_pairs(self):
        c=adaptive.calibrate(list(sample_set()),lambda:None)
        self.assertTrue(c["labels"][A]["eligible"])
        pred=dict(label=A,margin=.25)
        self.assertTrue(adaptive.accept(pred,c["labels"],"other_prediction"))
        self.assertTrue(adaptive.accept(pred,c["labels"],"unknown"))
        self.assertFalse(adaptive.accept(pred,c["labels"],B))
        self.assertFalse(adaptive.accept(dict(label=A,margin=.02),c["labels"],"unknown"))

    def test_nested_holdout(self):
        r=adaptive.audit(list(sample_set()),lambda:None)
        self.assertEqual((r["tested"],r["before"],r["after"],r["gained"],r["lost"]),(144,48,144,96,0))
        self.assertEqual(r["per_label"][A],dict(actual=96, predicted=96, correct=96))
        # Only one source demonstrates an error: holding it out must eliminate that rule.
        few=[(s,y,x,old if s==0 else y,start) for s,y,x,old,start in sample_set()]
        self.assertEqual(adaptive.audit(few,lambda:None)["changed"],0)
        self.assertEqual(adaptive.audit([r for r in few if r[0]<3],lambda:None)["tested"],0)

    def test_source_imbalance_and_hidden_loss(self):
        rows=[(src,A,B,i*12,.24) for src in range(3) for i in range(10)]
        # A later error in the same time block must count, regardless of record order.
        rows.append((0,B,B,1,.24))
        result=adaptive.rules({A:rows})[A]
        self.assertEqual(result["hits"],29)
        self.assertFalse(result["replace"])
        rows.extend((1,A,B,i*12,.24) for i in range(10,200))
        rows.append((0,B,B,13,.24))
        self.assertFalse(adaptive.rules({A:rows})[A]["eligible"])

    def test_context_and_subtype_evidence(self):
        for label, family, token, contact in [
                ("deepthroat","bj","near_base","mouth"), ("blowjob","bj","partial","mouth"),
                ("reverse_cowgirl","cowgirl","astride_away","pelvic"),
                ("cowgirl","cowgirl","astride_toward","pelvic"), ("doggy","doggy","rear_supported","pelvic")]:
            rows = gap_rows()
            cache = {visual.bounds(w):0 for w in rows}
            rows[0]["act"] = rows[2]["act"] = label
            h = dict(winner=family,votes=[family]*4,scores={family:.96},bj_support=4,
                     depth=dict(strong=True),times=[3.1,4,5,5.9],observations=[token]*4)
            rows[1]["vlm"].update(contacts=[contact]*4, hybrid=h)
            self.assertEqual(adaptive.bridge(t,rows,1,cache)["label"],label)
            self.assertEqual(t.context_suggestions(rows)[3,6]["label"],label)
            h["observations"][0] = ("partial" if token=="near_base" else "near_base") if family=="bj" else "side_by_side"
            self.assertIsNone(adaptive.bridge(t,rows,1,cache))
            self.assertIn(t.context_suggestions(rows)[3,6]["label"], ("intercourse","oral_unspecified"))
            rows[1]["vlm"]["reason"]="action changes within window"
            self.assertFalse(t.context_suggestions(rows))
            self.assertIsNone(adaptive.bridge(t,rows,1,cache))

    def test_short_gap_requires_two_checks(self):
        rows=gap_rows()
        cache={visual.bounds(r):0 for r in rows}
        self.assertEqual(adaptive.bridge(t,rows,1,cache)["label"],"handjob")
        for k,v in [("invalid",True),("vision_key",None),("reason","action changes within window"),
                    ("contacts",["feet"]*4)]:
            rows=gap_rows()
            rows[1]["vlm"][k]=v
            self.assertIsNone(adaptive.bridge(t,rows,1,cache))
        for k,v in [("source","vlm"),("act",A),("start",7)]:
            rows=gap_rows()
            rows[2][k]=v
            self.assertIsNone(adaptive.bridge(t,rows,1,cache))
        self.assertIsNone(adaptive.bridge(t,gap_rows(),1,{**cache,(0,300):visual.MASK}))

    def test_unattended_worker_and_private_queue(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            mem=visual.Memory(root,"test")
            rows=gap_rows()+[window(12,"unknown","unknown",False)]
            for i,r in enumerate(rows):
                mem.store("clip",r["start"],r["end"],i)
            path=root/"private.analysis.json"
            path.write_text(json.dumps(dict(video="clip.mp4",windows=rows,visual_id="clip",source_id="clip")))
            original=path.read_bytes()
            standard=root/"motion_library.refined.json"
            standard.write_bytes(b"old")
            with patch.object(desktop,"CACHE",root),patch.object(desktop,"OUT",standard),patch.object(
                    desktop,"new_memory",return_value=mem),patch.object(t,"load_specialist",side_effect=AssertionError),patch.object(
                    t.STOP,"cancelled",None,create=True),redirect_stdout(io.StringIO()):
                desktop.worker(dict(action="refine",adaptive=True,folder="",model="",key="",window=3,fast=False,
                                    device="cpu",no_system=False,recheck=False,stop=str(root/"stop")))
            output=json.loads((root/"motion_library.adaptive.json").read_text())
            report=json.loads((root/"adaptive.json").read_text())
            self.assertEqual(report["counts"]["bridged"],1)
            self.assertEqual(report["queue"][0]["start"],12)
            self.assertNotIn("private",str(output))
            self.assertNotIn("queue",output["refinement"])
            self.assertEqual(output["acts"]["handjob"]["seconds"],9)
            self.assertEqual(path.read_bytes(),original)
            self.assertEqual(standard.read_bytes(),b"old")


if __name__=="__main__":
    unittest.main()
