"""Offline tests for supervised visual learning and the conservative fast path."""
import argparse
from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"trainer"))
import trainer as t
import visual as v


class Visual(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.memory = v.Memory(folder.name, "test")
        self.x = random.Random(7).getrandbits(v.BITS)
        self.y = v.MASK ^ self.x

    def data(self, name, count=1):
        rows = []
        for act, x in [("handjob",self.x), ("footjob",self.y)]:
            for i in range(count):
                start = len(rows)*3
                rows.append(dict(act=act, start=start, end=start+3, source="manual",vlm={"act":"unknown"}))
                self.memory.store(name, start, start+3, x ^ i)
        return dict(fingerprint=name, visual_id=name, windows=rows)

    def test_weights_match_majority_and_ties(self):
        rng = random.Random(4)
        for n in (1,2,3,7,8,13,64):
            xs = [rng.getrandbits(v.BITS) for _ in range(n)]
            w, mask = v.prototype(xs)
            for k in range(32):
                score = 2*sum((x>>k)&1 for x in xs)-n
                self.assertEqual(((w>>k)&1, (mask>>k)&1), (score>0, score!=0))

    def test_checked_only_edits_and_restart(self):
        a = self.data("a")
        a["windows"][0]["source"] = "vlm"
        m = self.memory
        self.assertEqual(m.fit([a])["examples"],1)
        self.assertEqual(m.head.predict(self.y)["label"],"footjob")
        a["windows"][1]["act"]="custom_tag"
        new = v.Memory(self.path,"test")
        report = new.fit([a,a])
        self.assertEqual(report["labels"],{"custom_tag":1})
        self.assertEqual(new.head.predict(self.y)["label"],"custom_tag")
        self.assertFalse(new.head.predict(self.x)["label"])
        self.assertFalse(v.Memory(self.path,"new-backbone").fit([a])["examples"])
        a["windows"][1]["end"] -= 1
        self.assertEqual(new.fit([a])["missing"],1)
        a["windows"][1]["source"]="vlm"
        self.assertEqual(new.fit([a])["examples"],0)
        self.assertFalse(new.head.predict(self.y))

    def test_legacy_and_offline(self):
        f = self.path/"video.mp4"
        f.touch()
        a = dict(windows=self.data("foo",10)["windows"],video=str(f))
        grab = Mock(return_value=self.x)
        self.assertEqual(self.memory.fit([a])["missing"],16)
        self.assertEqual(self.memory.fit([a],grab)["examples"],16)
        f.unlink()
        self.assertEqual(v.Memory(self.path,"test").fit([a])["examples"],16)
        self.assertEqual(self.memory.fit([a],grab)["examples"],16)
        self.assertEqual(grab.call_count,16)

    def test_holdout_gate(self):
        a,b,c = [self.data(i,10) for i in "abc"]
        m = self.memory
        self.assertEqual(m.fit([a])["tested"],0)
        self.assertEqual(m.fit([a,b])["eligible"],[])
        self.assertEqual(m.fit([a,b,{**a,"fingerprint":"copy"}])["videos"],2)
        r = m.fit([a,b,c])
        self.assertEqual((r["tested"],r["correct"],r["baseline"]),(60,60,0))
        self.assertEqual(r["eligible"],["footjob","handjob"])
        m.for_video("a","a")
        self.assertEqual(len(m.external.groups["handjob"]),20)
        # Switch an entire video's labels. The held-out evaluation must expose the error.
        for w in c["windows"]:
            w["act"]="handjob" if w["act"]=="footjob" else "footjob"
        r=m.fit([a,b,c])
        self.assertEqual(r["eligible"],[])
        self.assertLess(r["correct"],r["tested"])

    def test_route_and_protected_labels(self):
        m = self.memory
        m.fit([self.data(i,10) for i in "abc"])
        m.for_video("new","new")
        summary=dict(winner="handjob",scores={"handjob":.96},votes=["handjob"]*4)
        self.assertEqual(m.shortcut(self.x,summary)["act"], "handjob")
        self.assertIsNone(m.shortcut(self.x,{**summary, "votes":["handjob"]*3+["unclear"]}))
        self.assertIsNone(m.shortcut(self.y,summary))
        self.assertIsNone(m.shortcut(self.x,{**summary, "winner":"titjob"}))
        scores = [{"handjob":.95,"bj":.01}]*4
        args=argparse.Namespace(device="cpu",specialist=Mock(score=Mock(return_value=scores),descriptor=self.x),
                                frames=4,width=640,memory=m,shortcut=True,visual_id="new")
        with patch.object(t,"grab_many",return_value=[b"jpeg"]*4), patch.object(t,"vlm_query",
                side_effect=lambda *a: dict(act="handjob",confidence=.91)) as call:
            result = t.query_window(args,"video",0,3,None,t.DEFAULT_LABELS)
            self.assertTrue(result["personal_route"])
            call.assert_not_called()
            args.shortcut=False
            t.query_window(args,"video",0,3,None,t.DEFAULT_LABELS)
            call.assert_called_once()
            args.shortcut=True
            args.retry_unknown=True
            t.query_window(args,"video",0,3,None,t.DEFAULT_LABELS)
            self.assertEqual(call.call_count,2)

    def test_unchecking_manual_only_interval(self):
        data = {"window":3,"windows":[dict(source="manual",act="custom",start=0,end=3,
                strokes=[[i*500,90 if i%2 else 10] for i in range(7)])]}
        w = t.relabel(data,[])["windows"][0]
        self.assertEqual(w["act"],"unknown")
        self.assertNotEqual(w["source"],"manual")


if __name__ == "__main__":
    unittest.main()
