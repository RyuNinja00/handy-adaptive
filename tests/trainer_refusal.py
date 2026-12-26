#!/usr/bin/env python3
"""A vision model that refuses (answers with no usable label) must not fool a long unattended run.

Checks that `trainer.py auto`
  - warns about a video whose slices all came back unusable, and does NOT count it as trained or build it into the
    library (it is redone on the next run);
  - stops after three such videos in a row, with a message that says what is likely wrong, instead of spending
    hours on nothing;
  - once the model gives real answers, the same videos are asked again and finish.
Needs python3 + ffmpeg.
"""
from mock_contacts import evidence
import http.server
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
TRAINER = os.environ.get("TRAINER_PY") or os.path.join(HERE, "..", "trainer", "trainer.py")
mode = {"refuse": True, "calls": 0}


class VLM(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = json.dumps(b)
        if "connection test" in text:
            content = '{"ok": true}'
        elif mode["refuse"]:
            mode["calls"] += 1
            content = "I'm sorry, but I can't help with describing that image."
        else:
            mode["calls"] += 1
            m = re.search(r"from (\d+)(?:\.\d+)?s to", text)
            act = "blowjob" if m and int(m.group(1)) < 30 else "handjob"
            content = json.dumps({"act": act, **evidence(b, act), "position": "x", "who_moves": "her",
                                  "movement": "m", "correspondence": "c", "confidence": 0.9})
        out = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(out)

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), VLM)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/v1"
W = tempfile.mkdtemp(prefix="refusal_")
DATA, CACHE, OUT = os.path.join(W, "data"), os.path.join(W, "cfg", "handy_cache"), os.path.join(W, "cfg", "lib.json")


def pair(name, seed):
    os.makedirs(DATA, exist_ok=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=160x120:d=60", "-pix_fmt", "yuv420p",
                    os.path.join(DATA, name + ".mp4")], check=True)
    rnd, t, up, acts = random.Random(seed), 0, True, []
    while t < 60000:
        t += rnd.uniform(200, 600)
        acts.append({"at": int(t), "pos": rnd.uniform(70, 98) if up else rnd.uniform(5, 45)}); up = not up
    json.dump({"version": "1.0", "actions": acts}, open(os.path.join(DATA, name + ".funscript"), "w"))


def auto(*extra):
    env = {**os.environ, "HANDY_CACHE": CACHE, "HANDY_OUT": OUT}
    r = subprocess.run([sys.executable, TRAINER, "auto", DATA, "--vlm-url", URL, "--model", "m", *extra],
                       capture_output=True, text=True, env=env)
    return r.returncode, r.stdout + r.stderr


def analyses():
    return {f: json.load(open(os.path.join(CACHE, f))) for f in os.listdir(CACHE) if f.endswith(".analysis.json")} if os.path.isdir(CACHE) else {}


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        raise SystemExit(1)


for i in range(5):
    pair(f"v{i}", i + 1)

code, out = auto()
an = analyses()
check(len(an) == 3, f"it stopped after three videos in a row got no usable answers ({len(an)} started)")
check(code != 0 and "refus" in out.lower(), "it says the model is probably refusing, and exits with an error")
check(not any(a.get("complete") for a in an.values()), "none of them is counted as trained")
check(not os.path.exists(OUT), "nothing was built from them")

code, out = auto("--unusable-limit", "0")
an = analyses()
check(len(an) == 5 and not any(a.get("complete") for a in an.values()), "optional continue mode leaves failures retryable")
check(not os.path.exists(OUT), "continuing never builds from failed replies")
mode["refuse"] = False
code, out = auto()
an = analyses()
check(code == 0 and len(an) == 5 and all(a["complete"] for a in an.values()), "with a working model the same videos are asked again and finish")
lib = json.load(open(OUT))
check(lib["sources"] == 5 and {"blowjob", "handjob"} <= set(lib["acts"]), "the library is built from real answers only")
print("\nall refusal checks passed")
