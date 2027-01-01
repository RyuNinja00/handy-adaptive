"""Generated signals and mocked local vision responses only. No user material."""
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import trainer_recovery27 as prior
from trainer_learning26 import np, release26, t, ROOT
from trainer_refine import window
if np is not None:
    import sequence28 as seq
    import regression28
    import verify28
    import personal
    import recovery27


@unittest.skipUnless(np is not None, "Needs trainer NumPy")
class SequenceTests(unittest.TestCase):
    setUp = prior.Recovery.setUp
    stage = prior.Recovery.stage
    dataset = prior.Recovery.dataset
    save = prior.Recovery.save

    def test_overlay(self):
        with ZipFile(ROOT/"dist/handy-adaptive-trainer.zip") as z:
            self.assertIsNone(z.testzip())
            self.assertIn("Handy Trainer/trainer/sequence28.py",z.namelist())
            for name in z.namelist():
                self.assertTrue(name.startswith("Handy Trainer/"))
                self.assertFalse(any(x in name for x in ("handy_cache",".hybrid","motion_library","handy-profile")))

    def test_readonly_and_revision(self):
        path=self.dataset()
        self.stage(mode="validated")
        old={p:p.read_bytes() for p in self.cache.iterdir() if p.suffix in (".json",".csv",".library")}
        result=self.stage(mode="sequence")
        self.assertEqual(result["audit"]["comparison"]["v28"],dict(filled=30,errors=0))
        self.assertEqual(result["counts"]["filled"],1)
        self.assertEqual(result["retention"][prior.D],dict(selected=1,usable=1,kept=1))
        (self.cache/"active-027").touch()
        (self.cache/"active-028").touch()
        self.assertEqual(release26.active(self.cache),"028")
        self.assertTrue(t.review_hints(self.cache,"partial")[0,3]["accepted"])
        out=self.root/"motion_library.personal-028.json"
        out.write_bytes(b"older")
        release26.publish(t,self.cache,out,None,result["digest"],"028")
        self.assertEqual(Path(str(out)+".previous").read_bytes(),b"older")
        self.assertEqual(out.read_bytes(),(self.cache/"preview-028.library").read_bytes())
        for file,data in old.items():
            self.assertEqual(file.read_bytes(),data)
        result=self.stage(mode="sequence")
        path.write_bytes(path.read_bytes()+b" ")
        with self.assertRaises(ValueError):
            release26.publish(t,self.cache,out,None,result["digest"],"028")

    def test_temporal_cut_and_no_label_leak(self):
        rows=[window(j*3,"arbitrary","handjob") for j in range(7)]
        for w in rows:
            w["vlm"].update(contacts=["hand"]*4,hybrid=dict(winner="handjob"))
        original=seq.context(t,rows,3)
        self.assertEqual(len(original),6)
        for w in rows:
            w.update(act="anything",notes="unrelated")
        self.assertEqual(seq.context(t,rows,3),original)
        self.assertEqual(seq.temporal(dict(_context=original),"handjob"),1)
        rows[2]["vlm"]["changed"]=True
        self.assertTrue(all(side==1 for side,*_ in seq.context(t,rows,3)))
        rows[4]["start"]+=.5
        self.assertFalse(seq.context(t,rows,3))

    def test_local_block_exclusion(self):
        x=np.ones(personal.RICH,dtype=np.float32)
        def s(i):
            return personal.Check(1,"handjob",x,dict(_video="a",start=i,end=i+3),"unknown","dense")
        w=s(25).row
        self.assertIsNone(seq.Anchors([s(24),s(27),s(20),s(38),s(48)]).match(1,w,x))
        anchors=seq.Anchors([s(0),s(12),s(48)])
        self.assertEqual(anchors.match(1,w,x),"handjob")
        self.assertIsNone(anchors.match(2,w,x))
        self.assertIsNone(anchors.match(1,dict(w,_video="alias"),x))

    def test_learned_depth(self):
        samples=[]
        for i in range(3):
            for label,obs,bottom in [("deepthroat","near_base",10),("blowjob","partial",48)]:
                w=prior.partial(0)
                w["vlm"]["hybrid"]["observations"]=[obs]*2
                w["strokes"]=[[x,max(bottom,y)] for x,y in w["strokes"]]
                samples.append(personal.Check(i,label,None,w,"unknown","dense"))
        self.assertIsNone(seq.Depth(samples[:2]).predict(samples[0].row))
        classifier=seq.Depth(samples)
        self.assertEqual([classifier.predict(s.row) for s in samples],[s.label for s in samples])
        self.assertEqual(seq.span(dict(windows=[samples[1].row]*5)),(0.,100.))

    def test_block_weights(self):
        s=personal.Check(0,"handjob",None,{"start":0},"unknown","dense")
        v={"visual":"handjob"}
        bad=personal.Check(0,"other",None,{"start":6},"unknown","dense")
        weight=seq.weight_table([(s,None,v)]*100+[(bad,None,v)])["handjob"]["visual"]
        self.assertEqual(weight["blocks"],1)
        self.assertEqual(weight["hits"],0)
        self.assertLess(weight["weight"],.5)

    def test_selection_diversity_and_verified(self):
        def item(i):
            return dict(id=f"video{i}@0",rate=1+i/10,amp=30,center=55)
        original=[item(i) for i in range(10)]
        recover=[item(i) for i in range(10,15)]
        ratings={"video0@0":1,"video14@0":-1}
        final=seq.retain(original,recover,10,ratings,{"video9@0":1},[],["video11@0"])
        self.assertEqual(len(final),10)
        self.assertIn(item(0),final)
        self.assertIn(item(9),final)
        self.assertIn(item(11),final)
        self.assertNotIn(item(14),final)
        self.assertEqual(sum(m in recover for m in final),2)
        self.assertEqual(seq.retain(original,recover,10,{m["id"]:1 for m in original},{},[]),original)

    def test_rejected_contact_requires_support(self):
        w=window(6,"unknown","unknown",False)
        w.update(_video="v",_context=(),_neighbors=None)
        w["vlm"].update(candidate="intercourse",contacts=["hand"]*4,frame_count=4,invalid=False,
                        reason="insufficient or conflicting frame evidence",hybrid=dict(winner="doggy",primary="unknown"))
        s=personal.Check(0,"",None,w,"unknown","dense")
        p=("doggy",.6,.8)
        votes={k:"doggy" for k in ("visual","specialist","local")}
        weights={"doggy":{k:dict(blocks=50,weight=.95) for k in votes}}
        self.assertEqual(seq.qualify(t,s,p,votes,weights),"same_video")
        self.assertIsNone(seq.qualify(t,s,p,votes,{}))
        for change in (dict(changed=True),dict(invalid=True),dict(verification=["hand"]),dict(second_read={}),
                       dict(hybrid=dict(winner="doggy",primary="unknown",observations=["front_supine"]))):
            before=w["vlm"]
            w["vlm"]=dict(before,**change)
            self.assertIsNone(seq.qualify(t,s,p,votes,weights))
            w["vlm"]=before

    def test_blind_retry_cache_and_negative(self):
        self.dataset(clear=True)
        args=SimpleNamespace(cache=str(self.cache),training=None,model="fake",no_system=False,
                             frames=4,width=640,specialist=SimpleNamespace(version="test"),vlm_url="local")
        video=self.root/"test.mp4"
        video.touch()
        good=prior.partial(0)["vlm"]
        good.update(act=prior.D,reason="",confidence=.91)
        good["hybrid"].update(observations=["near_base"]*2)
        with patch.object(t,"resolve_media",return_value=(str(video),"ok")),patch.object(t,"query_window",
                return_value=dict(invalid=True,reason="invalid JSON or label")) as query,patch.object(verify28,"retry",return_value=good) as retry:
            result=self.stage(mode="sequence_verify",verify_args=args)
            self.assertEqual(result["verification_detail"]["retry_complete"],1)
            self.assertEqual(result["routes"]["verified"],1)
            again=self.stage(mode="sequence_verify",verify_args=args)
            self.assertEqual(again["counts"]["reused_reads"],1)
            self.assertEqual(query.call_count,1)
            args.model="other"
            query.return_value=dict(good,act="blowjob")
            result=self.stage(mode="sequence_verify",verify_args=args)
            self.assertEqual(result["verification_detail"]["different_label"],1)
            self.assertEqual(retry.call_count,1)

    def test_retry_frames_blind_and_interruptible(self):
        w=prior.partial(0,False)
        args=SimpleNamespace(width=640,acts={"handjob":{"description":"test"}},retry_unknown=True,
                             specialist=SimpleNamespace(version="mock",score=lambda frames:[{"handjob":.97,"other":.01,"bj":.01}]*4))
        reply=json.dumps(dict(act="handjob",contacts=["hand"]*4,confidence=.96,changed=False))
        with patch.object(t,"grab_many",return_value=[b"data"]*4) as grab,patch.object(t,"visual_request",return_value=reply) as request:
            ans=verify28.retry(t,args,"test",w)
            self.assertEqual(ans["act"],"handjob")
            self.assertEqual(grab.call_args.args[2],512)
            self.assertEqual(len(set(grab.call_args.args[1])),4)
            self.assertNotIn("deepthroat",request.call_args.args[1])
            with patch.object(t.STOP,"check",return_value=True):
                with self.assertRaises(t.StopRequested):
                    verify28.retry(t,args,"test",w)
            self.assertEqual(grab.call_count,1)

    def test_qualification_failure_blocks_route(self):
        rows=[]
        for i in range(12):
            w=window(12*i,"doggy","unknown")
            w.update(_video="v",_context=(),_neighbors=None)
            rows.append((personal.Check(i%3,"doggy",np.ones(personal.RICH),w,"unknown","dense"),("doggy",.7,.8)))
        with patch.object(seq,"qualify",return_value="same_video"):
            self.assertTrue(seq.Engine(t,rows).rules["same_video"]["eligible"])
            rows[-1][0].label="other"
            self.assertFalse(seq.Engine(t,rows).rules["same_video"]["eligible"])
            self.assertFalse(seq.Engine(t,rows[:9]).rules["same_video"]["eligible"])

    def test_export_omits_private_text(self):
        secret="PRIVATE_IDENTIFIER"
        row=window(0,secret,"unknown")
        row.update(notes=secret,position=secret)
        row["vlm"].update(vision_key=secret,reason=secret,notes=secret)
        original=self.save(secret,[row])
        before=original.read_bytes()
        archive=self.root/"test.zip"
        regression28.export(self.cache,archive)
        with ZipFile(archive) as z:
            for path in z.namelist():
                self.assertNotIn(secret,path)
                self.assertNotIn(secret.encode(),z.read(path))
        self.assertEqual(original.read_bytes(),before)


if __name__=="__main__":
    unittest.main()
