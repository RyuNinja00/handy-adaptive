#!/usr/bin/env python3
"""Pause / Resume for `trainer.py auto` (the control page in the Docker container).

Checks that
  - Pause stops at once, builds the library from FINISHED videos only (not the half-done one), and keeps a
    dated copy in exports/ that can be downloaded from the page;
  - the half-done video's progress is kept, and no more model questions are asked while paused;
  - a restart (server reboot / container restart) while paused stays paused and does not export again;
  - Resume carries on where it stopped (does not start the half-done video over) and finishes everything;
  - a restart that was NOT paused (even a hard kill) just carries on by itself.
Needs python3 + ffmpeg.
"""
from mock_contacts import evidence
import http.server
import json
import os
import random
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
TRAINER = os.path.join(HERE, "..", "trainer", "trainer.py")
calls = {"n": 0}


class VLM(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = json.dumps(b)
        if "connection test" not in text:
            calls["n"] += 1
            time.sleep(0.25)
        m = re.search(r"from (\d+)(?:\.\d+)?s to", text)
        act = "blowjob" if m and int(m.group(1)) < 30 else "handjob"
        out = json.dumps({"choices": [{"message": {"content": json.dumps(
            {"act": act, **evidence(b, act), "position": "x", "who_moves": "her", "movement": "m", "correspondence": "c", "confidence": 0.9})}}]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(out)

    def log_message(self, *a):
        pass


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, *a):
        pass


srv = Server(("127.0.0.1", 0), VLM)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/v1"
W = tempfile.mkdtemp()
DATA = os.path.join(W, "Private")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make(name, seed):
    os.makedirs(DATA, exist_ok=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=160x120:d=60",
                    "-pix_fmt", "yuv420p", os.path.join(DATA, name + ".mp4")], check=True)
    rnd, t, up, acts = random.Random(seed), 0, True, []
    while t < 60000:
        t += rnd.uniform(200, 600)
        acts.append({"at": int(t), "pos": rnd.uniform(70, 98) if up else rnd.uniform(5, 45)}); up = not up
    with open(os.path.join(DATA, name + ".funscript"), "w") as f:
        json.dump({"version": "1.0", "actions": acts}, f)


class Run:
    def __init__(self, cfg):
        self.cfg, self.port = cfg, free_port()
        env = {**os.environ, "HANDY_CACHE": os.path.join(cfg, "handy_cache"), "HANDY_OUT": os.path.join(cfg, "motion_library.json")}
        self.p = subprocess.Popen([sys.executable, "-u", TRAINER, "auto", DATA, "--vlm-url", URL, "--model", "m",
                                   "--port", str(self.port)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
        self.cache, self.out = env["HANDY_CACHE"], env["HANDY_OUT"]

    def req(self, path, post=False):
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method="POST" if post else "GET", data=b"" if post else None)
        with urllib.request.urlopen(r, timeout=5) as x:
            return x.read()

    def status(self):
        for _ in range(100):
            try:
                return json.loads(self.req("/status"))
            except OSError:
                time.sleep(0.1)
        raise SystemExit("control page never came up")

    def wait_state(self, state, secs=40):
        t0 = time.time()
        while time.time() - t0 < secs:
            if self.status()["state"] == state:
                return True
            time.sleep(0.2)
        return False

    def analyses(self):
        out = {}
        for f in os.listdir(self.cache) if os.path.isdir(self.cache) else []:
            if f.endswith(".analysis.json"):
                out[f[:-len(".analysis.json")]] = json.load(open(os.path.join(self.cache, f)))
        return out


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        raise SystemExit(1)


runs = []
try:
    for i in range(3):
        make(f"v{i}", i + 1)

    # ---- pause while the second video is half done
    CFG = os.path.join(W, "config")
    r = Run(CFG); runs.append(r)
    t0 = time.time()
    while calls["n"] < 9 and time.time() - t0 < 60:       # video 1 = 6 windows; then 3 into video 2
        time.sleep(0.1)
    r.req("/pause", post=True)
    check(r.wait_state("paused"), "Pause: it stops and says Paused")
    an = r.analyses()
    done = [k for k, a in an.items() if a["complete"]]
    part = [k for k, a in an.items() if not a["complete"]]
    check(len(done) == 1 and len(part) == 1, f"one video finished, one half-done kept ({done}, {part})")
    lib = json.load(open(r.out))
    check(lib["sources"] == 1, "the library holds only the finished video, not the half-done one")
    ex = r.status()["exports"]
    check(len(ex) == 1 and json.loads(r.req("/download/" + ex[0])) == lib, "a dated copy was exported and can be downloaded")
    check(json.loads(r.req("/download/latest")) == lib, "the latest library can be downloaded too")
    n = calls["n"]; time.sleep(1.5)
    check(calls["n"] == n, "no more questions to the vision model while paused")
    kept = len(an[part[0]]["windows"])
    check(0 < kept < 6, f"the half-done video's progress was saved ({kept} slices)")

    # ---- the server restarts while paused
    r.p.send_signal(signal.SIGTERM); r.p.wait(timeout=30)
    check(json.load(open(os.path.join(CFG, "control.json")))["paused"] is True, "paused is written to disk")
    r2 = Run(CFG); runs.append(r2)
    check(r2.wait_state("paused"), "after a restart it is still paused")
    time.sleep(1.5)
    check(calls["n"] == n and len(r2.status()["exports"]) == 1, "...and asks nothing, and doesn't export again")

    # ---- resume
    r2.req("/resume", post=True)
    check(r2.p.wait(timeout=90) == 0, "Resume: it carries on and finishes")
    an2 = r2.analyses()
    check(len(an2) == 3 and all(a["complete"] for a in an2.values()), "all three videos are finished")
    check(calls["n"] - n < 6 + 6 + (6 - kept) + 1, f"it did not start the half-done video over ({calls['n'] - n} new calls)")
    check(json.load(open(r2.out))["sources"] == 3, "the final library has all three")

    # ---- a hard kill (power loss), not paused: just carries on by itself
    CFG2 = os.path.join(W, "config2")
    r3 = Run(CFG2); runs.append(r3)
    base = calls["n"]
    while calls["n"] < base + 8:
        time.sleep(0.1)
    r3.p.kill(); r3.p.wait()
    saved = r3.analyses()
    check(any(not a["complete"] for a in saved.values()) or len(saved) >= 1, "work was on disk when it was killed")
    check(not os.path.exists(os.path.join(CFG2, "control.json")), "(it was never paused)")
    r4 = Run(CFG2); runs.append(r4)
    check(r4.p.wait(timeout=120) == 0 and len(r4.analyses()) == 3 and all(a["complete"] for a in r4.analyses().values()),
          "after the kill it restarts by itself and finishes all three")
    print("\nall pause / resume checks passed")
finally:
    for x in runs:
        if x.p.poll() is None:
            x.p.kill()
    shutil.rmtree(W, ignore_errors=True)
