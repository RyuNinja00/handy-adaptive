"""Synthetic evidence, no network, no media, no device."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"trainer"))
import trainer as t
import desktop


def window(kind="depth", start=0):
    h = dict(winner="bj", primary="blowjob", votes=["bj"]*4, scores={"bj":.98},
             observations=["near_base"]*4, times=[start+x for x in (.2, .8, 1.6, 2.2)])
    a = dict(act="unknown", contacts=["mouth"]*4, candidate="blowjob", frame_count=4,
             reason="visual depth lacks repeated low points or a sustained low hold",
             confidence=0, invalid=False, hybrid=h, vision_key="K", notes="")
    if kind == "pose":
        h.update(winner="cowgirl", votes=["cowgirl"]*4, scores={"cowgirl":.98},
                 observations=["front_supine"]*4, primary="intercourse")
        a.update(contacts=["pelvic"]*4, candidate="intercourse",
                 reason="specialist suggests cowgirl, posture suggests missionary")
    if kind == "mixed":
        h.pop("times")
        h.pop("observations")
        a.update(contacts=["hand", "mouth", "both", "both"], candidate="oral_manual",
                 reason="insufficient or conflicting frame evidence")
    points = [[start*1000+i*250, 80 if i%2 else 20] for i in range(13)]
    return dict(start=start, end=start+3, act="unknown", source="vlm", strokes=points,
                features=t.window_features(points,start*1000,(start+3)*1000), vlm=a, confidence=0)


def options():
    expert = Mock(version="fixture")
    expert.score.return_value = [{"bj":.97, "doggy":.02}]*4
    return SimpleNamespace(consensus=True, specialist=expert, width=640, hybrid=True)


class Consensus(unittest.TestCase):
    def test_strict_parent_only(self):
        self.assertEqual(t.consensus_decision(window()), ("oral_unspecified", "depth"))
        self.assertEqual(t.consensus_decision(window("pose")), ("intercourse", "pose"))
        for change in [dict(source="manual"), dict(act="custom"), dict(act="idle"), dict(start=.5)]:
            self.assertIsNone(t.consensus_decision({**window(), **change}))
        for change in [dict(vision_key=None),dict(invalid=True),dict(frame_count=3),
                       dict(contacts=["unclear"]*4),dict(reason="action changes within window")]:
            w=window()
            w["vlm"].update(change)
            self.assertIsNone(t.consensus_decision(w))
        for change in [dict(votes=["bj"]*3+["unclear"]),dict(scores={"bj":.89}),
                       dict(times=[0]*4),dict(times=["bad"]*4),dict(scores=[]),
                       dict(observations=["near_base"]*2),dict(observations=["other"]*4)]:
            w=window()
            w["vlm"]["hybrid"].update(change)
            self.assertIsNone(t.consensus_decision(w))

    def test_opt_in_and_no_duplicate_inference(self):
        w=window("mixed")
        args=options()
        with patch.object(t,"grab_many",return_value=[b"a"]*4) as grab, patch.object(
                t,"visual_request",return_value=json.dumps(dict(contacts=["both"]*4,changed=False))) as request:
            args.consensus=False
            self.assertFalse(t.check_consensus(args,"fixture",w))
            args.consensus=True
            self.assertFalse(t.check_consensus(args,"fixture",dict(w,source="manual")))
            self.assertTrue(t.check_consensus(args,"fixture",w))
            self.assertFalse(t.check_consensus(args,"fixture",w))
            self.assertEqual(grab.call_count,1)
            self.assertEqual(request.call_count,1)
            self.assertNotIn("oral_manual", request.call_args.args[1])
            self.assertNotIn("Script context",request.call_args.args[1])
            self.assertEqual(t.consensus_decision(w),("oral_unspecified","mixed"))
            self.assertEqual(w["act"], "unknown")
            w["vlm"]["vision_key"]="another model"
            self.assertIsNone(t.consensus_decision(w))

    def test_training_path_with_cached_first_read(self):
        args=options()
        args.__dict__.update(window=3,vlm_url="mock",vision_key="K",vlm_notes=False)
        w=window("mixed")
        cached={(0.,3.): w["vlm"]}
        save=Mock()
        with patch.object(t,"grab_many",return_value=[b"x"]*4), patch.object(
                t,"visual_request",return_value=json.dumps(dict(contacts=["mouth"]*4,changed=False))) as model, patch.object(
                t,"query_window", side_effect=AssertionError("unneeded first pass")):
            for repeat in range(2):
                rows=[]
                t.analyze_windows(args,"fixture",w["strokes"],cached,[],[],rows,save)
                self.assertEqual(rows[0]["act"], "unknown")
                self.assertEqual(t.consensus_decision(rows[0]),("oral_unspecified","mixed"))
            self.assertEqual(model.call_count,1)
            self.assertEqual(save.call_count,1)

    def test_retry_requires_two_distinct_supported_reads(self):
        w=window("mixed")
        answer=dict(w["vlm"],contacts=["mouth","mouth","both","mouth"])
        self.assertEqual(t.retry_agreement(w,answer)["act"],"oral_unspecified")
        self.assertEqual(w["act"],"unknown")
        for bad in (dict(contacts=["mouth"]*3+["hand"]), dict(invalid=True),
                    dict(reason="action changes within window"), dict(frame_count=3)):
            self.assertEqual(t.retry_agreement(w,dict(answer,**bad))["act"],"unknown")
        w["vlm"]["contacts"]=["mouth","hand"]*2
        self.assertTrue(t.consensus_route(w)[2])
        self.assertIsNone(t.consensus_decision(w))
        self.assertEqual(t.retry_agreement(w,answer)["act"],"unknown")

    def test_cached_recheck_time_and_failed_frame_count(self):
        args=options()
        p=args.progress=desktop.VideoProgress(1,1,"file.mp4")
        with patch.object(desktop,"emit") as emit, patch.object(t,"grab_many",return_value=[]):
            p.begin(1,1,0,3,3)
            self.assertFalse(t.check_consensus(args,"fixture",window("mixed")))
            p.complete(False)
            final=emit.call_args.kwargs["video"]
            self.assertEqual((final["done"], final["analyzed"], final["extra"]), (1,1,1))

    def test_disagreement_and_invalid_second_read(self):
        for reply in ['{}', '{"changed":false}', json.dumps(dict(contacts=["both"]*4,changed=True)),
                      json.dumps(dict(contacts=["other"]*4,changed=False))]:
            w=window("mixed")
            with patch.object(t,"grab_many",return_value=[b"x"]*4), patch.object(t,"visual_request",return_value=reply):
                t.check_consensus(options(),"fixture",w)
                self.assertIsNone(t.consensus_decision(w))
        args=options()
        args.specialist.score.return_value=[{"bj":.02,"doggy":.99}]*4
        with patch.object(t,"grab_many",return_value=[b"x"]*4), patch.object(t,"visual_request") as req:
            t.check_consensus(args,"fixture",w)
            req.assert_not_called()
            self.assertIsNone(t.consensus_decision(w))

    def test_export_isolated_and_reversible(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            root=Path(d)
            clip=root/"fixture.analysis.json"
            owner=dict(window(start=0),act="oral_unspecified",source="manual",confidence=1)
            clip.write_text(json.dumps(dict(video="clip.mp4",windows=[owner,window(start=3),window("pose",6)])))
            original=clip.read_bytes()
            out=root/"motion_library.json"
            with patch.object(desktop,"CACHE",root),patch.object(desktop,"OUT",out),patch.object(t,"chat",side_effect=AssertionError):
                ui=desktop.Desktop()
                ui.perform(dict(action="build",folder="",consensus=False))
                old=out.read_bytes()
                ui.perform(dict(action="build",folder="",consensus=True))
                lib=json.loads(ui.output.read_text())
                self.assertEqual(ui.output.name,"motion_library.consensus.json")
                self.assertEqual(lib["consensus"]["included_seconds"],6)
                self.assertEqual(lib["acts"]["intercourse"]["seconds"],3)
                self.assertEqual(out.read_bytes(),old)
                before=json.loads(old)["acts"]["oral_unspecified"]["motifs"]
                self.assertTrue(before)
                for m in before:
                    self.assertIn(m,lib["acts"]["oral_unspecified"]["motifs"])
                self.assertEqual(clip.read_bytes(),original)

    def test_benchmark_blind_paired(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            f=Path(d)
            (f/"test.mp4").touch()
            sample=dict(window("pose"),source="manual",act="intercourse")
            p=f/"sample.analysis.json"
            p.write_text(json.dumps(dict(video=str(f/"test.mp4"),windows=[sample])))
            before=p.read_bytes()
            args=options()
            args.__dict__.update(cache=d,training=d,per_label=10,frames=4,model="test",report=str(f/"r.json"))
            with patch.object(t,"self_test",return_value=None),patch.object(t,"load_specialist"),patch.object(
                    t,"query_window",return_value=window("pose")["vlm"]) as infer:
                t.benchmark(args)
                self.assertEqual(infer.call_count,1)
            r=json.loads(Path(args.report).read_text())
            self.assertEqual((r["accuracy"],r["consensus"]["accuracy"],r["added_only"]["windows"]),(0,1,1))
            self.assertEqual(p.read_bytes(),before)
            self.assertNotIn("test.mp4",str(r))

    def test_provisional_excluded_from_disagreements(self):
        w=dict(window(),source="manual",act="handjob")
        w["vlm"]["vision_key"]=None
        with patch.object(t,"saved_analyses",return_value=[dict(windows=[w])]):
            p=t.act_profile("unused")["handjob"]
            self.assertEqual((p["manual_n"],len(p["manual"])),(0,1))


if __name__ == "__main__":
    unittest.main()
