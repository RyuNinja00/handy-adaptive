"""Read-only audit, local transport and real frame decode against a synthetic fixture."""
import copy
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research"))
import audit
import connector
import lab
import vision


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.cache = self.root/"handy_cache"
        self.cache.mkdir()
        self.file = self.cache/"private-filename.analysis.json"
        self.video = self.root/"user-video.mp4"
        self.w = dict(start=0, end=3, source="manual", act="handjob",
                      strokes=[[0,20],[600,80],[1400,0],[2000,90],[3000,10]],
                      vlm=dict(act="footjob", vision_key="key", confidence=.82),
                      notes="private note", features=audit.t.hold_features(3,0,0))
        self.data = dict(video=str(self.video), complete=True, windows=[self.w])
        self.save()

    def save(self):
        self.file.write_text(json.dumps(self.data), encoding="utf8")

    def test_aggregate_redaction_and_historical_scoring(self):
        self.data["windows"].append(dict(self.w, act="sensitive_custom", start=3, end=6))
        self.save()
        before = self.file.read_bytes()
        report, _ = audit.inspect_training_cache(self.cache)
        self.assertEqual(report["exact_history"]["accepted_errors"], 2)
        for term in ("private-filename", "sensitive_custom", "private note","user-video"):
            self.assertNotIn(term, json.dumps(report)+audit.markdown(report))
        self.assertEqual(self.file.read_bytes(), before)

    def test_unknown_broad_and_stale(self):
        self.w["vlm"]["vision_key"] = None
        self.data["windows"].append(dict(self.w, act="oral_unspecified"))
        self.save()
        report, _ = audit.inspect_training_cache(self.cache)
        self.assertEqual(report["inventory"]["broad_checks"], 1)
        self.assertIsNone(report["exact_history"]["accuracy"])
        self.assertIn("No comparable",audit.markdown(report))
        self.assertEqual(audit.summary([("a","unknown")])["abstained"],1)

    def test_source_alias_chain(self):
        for i,(media,script) in enumerate([("1","a"),("2","b"),("1","b")]):
            self.file = self.cache/f"{i}.analysis.json"
            self.data.update(video=media, visual_id=media, fingerprint=script)
            self.save()
        (self.cache/"private-filename.analysis.json").unlink()
        report, _ = audit.inspect_training_cache(self.cache)
        self.assertEqual(report["inventory"]["checked_groups"],1)

    def test_timing_and_queue(self):
        self.w.update(source="vlm", act="unknown", vlm={"frame_count":4})
        self.save()
        report, queue = audit.inspect_training_cache(self.cache)
        self.assertEqual(len(queue),1)
        self.assertEqual(report["timing"]["0"]["guided4"]["n"],1)
        plan, spans = audit.motion(self.w["strokes"],self.w)
        self.assertTrue(all(i/4 < t < (i+1)/4 for i,t in enumerate(plan)))
        self.assertGreaterEqual(sum(spans[d][2]-spans[d][0] for d in (-80,0,80)), -1e-9)
        self.assertIsNone(audit.motion([[0,10],[3000,10]],self.w))

    def test_missing_and_malformed(self):
        self.file.unlink()
        with self.assertRaisesRegex(ValueError, "No analysis"):
            audit.records(self.cache)
        self.file.write_text("{")
        with self.assertRaisesRegex(ValueError, "malformed"):
            audit.records(self.cache)
        self.save()
        with self.assertRaisesRegex(ValueError, "No eligible"):
            vision.candidates(self.cache, self.root, 1, audit.t.BUILTIN_ACTS)

    def test_cli_snapshot(self):
        env = dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root))
        subprocess.run([sys.executable,"-I","-B",str(ROOT/"research/lab.py"),"audit",str(self.cache)],
                       env=env, cwd=self.root, capture_output=True, check=True)
        report, = (self.root/"HandyResearchRuns").glob("*/*.md")
        self.assertIn(report.name,(report.parent/"First-question.txt").read_text())
        self.assertLess(report.stat().st_size, 10500)
        self.assertEqual(list(self.cache.iterdir()),[self.file])

    def test_mcp_no_network_beyond_loopback(self):
        report, _ = audit.inspect_training_cache(self.cache)
        with connector.server(report,None,0,"test") as http:
            threading.Thread(target=http.serve_forever,daemon=True).start()
            try:
                def call(method,params,token="test",origin=None):
                    conn = HTTPConnection("127.0.0.1",http.server_port,timeout=15)
                    headers={"Content-Type":"application/json","Authorization":"Bearer "+token}
                    if origin:
                        headers["Origin"]=origin
                    conn.request("POST","/mcp",json.dumps(dict(jsonrpc="2.0",id=1,method=method,params=params)),headers)
                    response=conn.getresponse()
                    raw=response.read()
                    conn.close()
                    return response.status,json.loads(raw) if response.status==200 else {}
                self.assertEqual(call("initialize",{},"bad")[0],401)
                self.assertEqual(call("initialize",{},origin="https://example.org")[0],403)
                self.assertIn("capabilities",call("initialize",{})[1]["result"])
                listed=call("tools/list",{})[1]["result"]["tools"]
                self.assertEqual(len(listed),8)
                for tool in listed:
                    msg=call("tools/call",dict(name=tool["name"]))[1]["result"]
                    self.assertFalse(msg["isError"])
                    self.assertNotIn("private-filename",str(msg))
                for name in ("create_experimental_branch","read_file","inspect_training_cache"):
                    self.assertIn("error",call("tools/call",dict(name=name,arguments={"path":"x"}))[1])
            finally:
                http.shutdown()

    def test_vision_and_paired_comparison(self):
        requests = []
        class Model(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append(body)
                label = body["model"]
                answer = dict(act=label,confidence=.9,contacts=[audit.t.CONTACTS[label]]*4,changed=False)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"choices":[{"message":{"content":json.dumps(answer)}}]}).encode())

        subprocess.run(["ffmpeg","-loglevel","error","-f","lavfi","-i","testsrc2=size=160x90:rate=24",
                        "-t","3.2","-c:v","mpeg4",str(self.video)],check=True)
        self.data["visual_id"]=audit.visual.media_id(str(self.video))
        self.save()
        with HTTPServer(("127.0.0.1",0), Model) as http:
            threading.Thread(target=http.serve_forever,daemon=True).start()
            try:
                def run(model,mode):
                    return vision.trial(self.cache,self.root,http.server_port,model,1,mode)
                a=run("footjob","fixed")
                b=run("handjob","fixed")
                c=run("handjob","guided")
            finally:
                http.shutdown()
        self.assertEqual(len(requests),3)
        self.assertEqual(len(requests[0]["messages"][-1]["content"]),5)
        self.assertNotIn("private note",str(requests))
        self.assertNotIn("user-video",str(a))
        self.assertEqual(vision.compare_vision_models(a,b)["changes"],{"wrong to correct":1})
        self.assertEqual(vision.compare_vision_models(b,c)["second"]["correct"],1)
        with self.assertRaises(ValueError):
            vision.compare_vision_models(a,c)
        for field in ("frames","truth","input","source"):
            changed=copy.deepcopy(b)
            next(iter(changed["rows"].values()))[field]="mismatch"
            with self.assertRaises(ValueError):
                vision.compare_vision_models(a,changed)
        self.video.write_bytes(b"replacement")
        with self.assertRaisesRegex(ValueError, "No eligible"):
            run("footjob","fixed")

    def test_explicit_local_branch_only(self):
        with self.assertRaises(ValueError):
            lab.create_experimental_branch("--force")
        with patch.object(lab,"ROOT",self.root):
            with self.assertRaises(ValueError):
                lab.create_experimental_branch("sample")


if __name__ == "__main__":
    unittest.main()

