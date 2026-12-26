"""Private-cache-free, CPU-only learning and rollback tests."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"trainer"))
import trainer as t
import visual
import refine
import desktop

A, B = "custom_wave", "standing"


def window(start, label, old, manual=True):
    pts = [[start*1000+i*250, 85 if i%2 else 15] for i in range(13)]
    return dict(start=start, end=start+3, act=label, strokes=pts, notes="", confidence=.99,
                source="manual" if manual else "vlm", features=t.window_features(pts,start*1000,(start+3)*1000),
                vlm=dict(act=old, confidence=.99, vision_key="real"))


class Refinement(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.mem = visual.Memory(self.root, "test")
        self.out = self.root/"motion_library.refined.json"

    def save(self, media, rows, fp=None):
        path = self.root/(media+".analysis.json")
        path.write_text(json.dumps(dict(fingerprint=fp or media, visual_id=media,
                                        video=media+".mp4", windows=rows)))
        return path

    def teach(self, n=3, wrong=True, same=False):
        for k in range(n):
            name = "video"+str(k)
            rows = []
            for i in range(16):
                label = B if i%2 else A
                w = window(12*i, label, B if wrong else label)
                self.mem.store(name,w["start"],w["end"],visual.MASK if label == B else i)
                rows.append(w)
            self.save(name,rows,"shared" if same else name)

    def target(self):
        rows = [window(0,"unknown","unknown",False),window(3,B,B,False),window(6,B,A),
                window(9,"unknown","unknown",False),window(12,"unknown","unknown",False)]
        rows[3]["vlm"]["vision_key"]=None
        rows[4]["vlm"]["reason"]="action changes within window"
        for w in rows:
            self.mem.store("new", w["start"], w["end"], 0)
        return self.save("new",rows)

    def run_refine(self):
        with redirect_stdout(io.StringIO()), patch.object(t,"chat",side_effect=AssertionError):
            return refine.run(t,self.root,self.out,self.mem,lambda *args:None)

    def test_false_positive_repro_both_refiners(self):
        for label in ("titjob", "deepthroat", "blowjob", "cowgirl", "reverse_cowgirl", "doggy"):
            with self.subTest(label=label), patch.object(sys.modules[__name__], "A", label):
                self.teach()
                target = self.target()
                data = json.loads(target.read_text())
                data["windows"] = data["windows"][:2]
                for w in data["windows"]:
                    w["vlm"].update(invalid=False, contacts=[t.CONTACTS[label]]*4,
                        reason="conflicting postures in focused frames" if label != "titjob" else "")
                target.write_text(json.dumps(data))
                for mode in (False, True):
                    with redirect_stdout(io.StringIO()):
                        r = refine.run(t,self.root,self.out,self.mem,lambda *args:None,adaptive=mode)
                    self.assertIn(label, r["eligible"])
                    self.assertEqual(r["decisions"], [])
                    self.assertTrue(any(item["label"] == label for item in r["blocked"]))
                    out = json.loads(self.out.read_text())
                    self.assertNotIn("blocked", out["refinement"])
                    self.assertFalse(any(m["id"].startswith("new@0~auto-")
                                         for m in out["acts"][label]["motifs"]))

    def test_refine_and_learn_use_relocated_pair(self):
        from trainer_media import make_script
        from unittest.mock import Mock
        video = self.root/"original.mp4"
        video.write_bytes(b"clip")
        key = visual.media_id(video)
        folder = self.root/"share"
        folder.mkdir()
        moved = video.rename(folder/video.name)
        fp = make_script(moved.with_suffix(".funscript"))
        data = dict(video=str(video), visual_id=key, fingerprint=fp, windows=[window(0,A,B)])
        (self.root/"old.analysis.json").write_text(json.dumps(data))
        extract = Mock(return_value=16)
        with redirect_stdout(io.StringIO()):
            r = refine.run(t,self.root,self.out,self.mem,lambda *args:None,extract,training_dir=folder)
        self.assertEqual(r["examples"],1)
        self.assertEqual(extract.call_args.args[0],str(moved))
        self.assertEqual(self.mem.features(key)[0,300],16)
        data["windows"].append(window(3,B,B))
        self.mem.fit([data],extract,resolver=lambda d:t.resolve_media(d,folder)[0])
        self.assertEqual(self.mem.features(key)[300,600],16)
        self.mem.fit([data],extract,resolver=Mock(side_effect=AssertionError("unneeded network read")))

    def test_learning_and_rollback(self):
        self.teach()
        target=self.target()
        original=self.root/"motion_library.json"
        original.write_bytes(b'{}')
        before={p:p.read_bytes() for p in self.root.glob("*.json")}
        r=self.run_refine()
        self.assertEqual((r["examples"],r["sources"]),(49,4))
        self.assertEqual([(d["start"],d["label"]) for d in r["decisions"]],[(0,A),(3,A)])
        self.assertTrue(r["labels"][A]["replace"])
        self.assertFalse(r["labels"][B]["replace"])
        self.assertEqual(before,{p:p.read_bytes() for p in before})
        body=json.loads(self.out.read_text())
        self.assertNotIn("decisions",body["refinement"])
        self.assertTrue(any(m["id"].startswith("new@") and "~auto-" in m["id"]
                            for m in body["acts"][A]["motifs"]))
        self.assertTrue(any(m["id"]=="new@6000" for m in body["acts"][B]["motifs"]))
        self.assertEqual(self.run_refine(),r)
        previous=self.out.read_bytes()
        p=self.root/"video0.analysis.json"
        data=json.loads(p.read_text())
        for w in data["windows"]:
            w["source"]="vlm"
        p.write_text(json.dumps(data))
        self.assertFalse(self.run_refine()["eligible"])
        self.assertEqual(Path(str(self.out)+".previous").read_bytes(),previous)
        self.assertEqual(target.read_bytes(),before[target])

    def test_no_paired_success_no_replacement(self):
        self.teach(wrong=False)
        self.target()
        r=self.run_refine()
        self.assertEqual([d["start"] for d in r["decisions"]],[0])
        self.assertEqual(r["counts"]["deferred"],2)

    def test_duplicates_and_same_video(self):
        self.teach(same=True)
        self.target()
        r=self.run_refine()
        self.assertEqual((r["sources"],r["eligible"],r["decisions"]),(2,[],[]))
        groups=refine.groups([({"video":"v"+str(i),"fingerprint":fp},m)
                              for i,(fp,m) in enumerate([("a","1"),("b","1"),("b","2")])])
        self.assertEqual(len(set(groups)),1)

    def test_ambiguous_and_insufficient(self):
        self.teach(n=2)
        self.target()
        self.assertFalse(self.run_refine()["decisions"])
        self.teach()
        self.mem.store("new",0,3,int("10"*1024,2))
        self.assertEqual([d["start"] for d in self.run_refine()["decisions"]],[3])

    def test_interrupt(self):
        self.teach()
        self.out.write_bytes(b"old")
        with patch.object(t.STOP,"check",return_value=True),self.assertRaises(t.StopRequested):
            self.run_refine()
        self.assertEqual(self.out.read_bytes(),b"old")

    def test_shortlist(self):
        rows=[window(i*15,A,A,False) for i in range(24)]
        rows[0]["source"]="manual"
        rows[-1]["personal"]=dict(label=B)
        t.shortlist(rows,{visual.bounds(w):0 for w in rows})
        self.assertEqual([w for w in rows if w.get("practice")],[rows[-1]])
        for w in rows:
            w.pop("practice",None)
        t.shortlist(rows,{})
        self.assertEqual(sum(bool(w.get("practice")) for w in rows),12)

    def test_benchmark_nested_moves(self):
        data=dict(video=str(self.root/"missing"/"clip.mp4"))
        for name in ["nested", "duplicate"]:
            d=self.root/name
            d.mkdir()
            video=d/"clip.mp4"
            video.touch()
            script=d/"clip.funscript"
            script.write_text(json.dumps(dict(actions=[dict(at=i*500,pos=(i%2)*80) for i in range(12)])))
            data["fingerprint"]="wrong"
            self.assertIsNone(t.benchmark_video(data,str(self.root),{}))
            data["fingerprint"]=t.fingerprint(t.extrema(t.load_funscript(script)))
            self.assertEqual(t.benchmark_video(data,str(self.root),{}),str(video) if name=="nested" else None)

    def test_feature_reuse_and_changed_media(self):
        video=self.root/"old.mp4"
        video.write_bytes(b"video")
        path=self.root/"old.analysis.json"
        path.write_text(json.dumps(dict(video=str(video),windows=[window(0,A,B)])))
        from unittest.mock import Mock
        extract=Mock(return_value=12)
        with redirect_stdout(io.StringIO()):
            for i in range(2):
                result=refine.run(t,self.root,self.out,self.mem,lambda *a:None,extract)
                self.assertEqual(result["examples"],1)
            video.write_bytes(b"replacement")
            data=json.loads(path.read_text())
            data["windows"].append(window(3,B,B))
            path.write_text(json.dumps(data))
            result=refine.run(t,self.root,self.out,self.mem,lambda *a:None,extract)
            self.assertEqual(result["counts"]["missing"],1)
        extract.assert_called_once()

    def test_worker_offline(self):
        self.teach()
        self.target()
        with patch.object(desktop,"CACHE",self.root),patch.object(desktop,"OUT",self.root/"standard.json"),patch.object(
                desktop,"new_memory",return_value=self.mem),patch.object(t,"load_specialist",side_effect=AssertionError),patch.object(
                t.STOP,"cancelled",None,create=True),redirect_stdout(io.StringIO()):
            desktop.worker(dict(action="refine",folder="",model="",key="",window=3,fast=False,device="cpu",
                                no_system=False,recheck=False,stop=str(self.root/"stop")))
        self.assertTrue(self.out.exists())
        self.assertEqual(len(json.loads((self.root/"refinement.json").read_text())["decisions"]),2)


if __name__ == "__main__":
    unittest.main()
