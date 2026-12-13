#!/usr/bin/env python3
"""Guided mode and a model server that wants an API key (LM Studio's authentication setting).

  - an address typed without http:// or /v1 is accepted;
  - a 401 is explained, the key is asked for, a wrong key is refused and asked again, the right one works and is
    sent with every request (model list, image test, analysis);
  - a server found on its own (VLM_URL) that wants a key is handled the same way;
  - VLM_API_KEY skips the question;
  - Enter at the key question skips the vision model instead of crashing;
  - an address that cannot be reached asks again instead of ending the program.
Needs python3 + ffmpeg.
"""
from mock_contacts import evidence
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
KEY = "secret-key"
seen = {"auth": [], "denied": 0}


class VLM(http.server.BaseHTTPRequestHandler):
    def _ok(self):
        auth = self.headers.get("Authorization", "")
        if auth == f"Bearer {KEY}":
            seen["auth"].append(self.command)
            return True
        seen["denied"] += 1
        self.send_response(401); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(b'{"error":"Unauthorized"}')
        return False

    def do_GET(self):
        if self._ok():
            self._send({"data": [{"id": "vision-model"}]})

    def do_POST(self):
        n = int(self.headers["Content-Length"]); body = self.rfile.read(n)
        if not self._ok():
            return
        text = body.decode("utf-8", "replace")
        if "connection test" in text:
            return self._send({"choices": [{"message": {"content": '{"ok": true}'}}]})
        self._send({"choices": [{"message": {"content": json.dumps(
            {"act": "blowjob", **evidence(json.loads(body), "blowjob"), "position": "x", "who_moves": "her", "movement": "m", "correspondence": "c", "confidence": 0.9})}}]})

    def _send(self, o):
        out = json.dumps(o).encode()
        try:
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(out)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), VLM)
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]
BARE = f"127.0.0.1:{PORT}"                       # as typed: no http://, no /v1
W = tempfile.mkdtemp()
ROOT = os.path.join(W, "handy-adaptive")
shutil.copytree(os.path.join(HERE, "..", "trainer"), os.path.join(ROOT, "trainer"))
T = os.path.join(ROOT, "trainer", "trainer.py")
CACHE = os.path.join(ROOT, "handy_cache")
TRAIN = os.path.join(W, "clips")
LAST = []


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        print(LAST[0] if LAST else "")
        raise SystemExit(1)


def clip():
    os.makedirs(TRAIN, exist_ok=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=160x120:d=20", "-pix_fmt", "yuv420p",
                    os.path.join(TRAIN, "a.mp4")], check=True)
    acts, t, up = [], 0, True
    while t < 20000:
        t += 420
        acts.append({"at": t, "pos": 92 if up else 15}); up = not up
    with open(os.path.join(TRAIN, "a.funscript"), "w") as f:
        json.dump({"version": "1.0", "actions": acts}, f)


def run(answers, **env):
    base = {k: v for k, v in os.environ.items() if k not in ("VLM_URL", "VLM_API_KEY")}
    shutil.rmtree(CACHE, ignore_errors=True)
    r = subprocess.run([sys.executable, T], input="\n".join(answers) + "\n", capture_output=True, text=True,
                       env={**base, "PYTHONUNBUFFERED": "1", **env}, timeout=300)
    LAST[:] = [r.stdout + r.stderr]
    return r


def trained():
    return len([f for f in os.listdir(CACHE) if f.endswith(".analysis.json")]) if os.path.isdir(CACHE) else 0


TAIL = ["", "n", "n", "1", "n", "n"]            # model (the only one), add acts?, flagged acts?, detail, review?, build?
try:
    clip()

    print("- typed address, wrong key then the right one")
    r = run([TRAIN, BARE, "wrong-key", KEY, *TAIL])
    check(r.returncode == 0 and "Traceback" not in r.stdout + r.stderr, "no crash")
    check("wants an API key" in r.stdout, "a 401 is explained")
    check("That key was not accepted" in r.stdout, "a wrong key is refused and asked again")
    check("Using vision-model" in r.stdout, "the right key lists the models")
    check("Testing that the model accepts images... OK" in r.stdout, "the key is sent with the image test too")
    check(trained() == 1, "and with the analysis requests")
    check("Authorization" not in r.stdout and KEY not in r.stdout, "the key is not printed")

    print("- a server found by itself (VLM_URL) that wants a key")
    r = run([TRAIN, KEY, *TAIL], VLM_URL=f"http://{BARE}/v1")
    check("Found your server at" in r.stdout and "but it wants an API key" in r.stdout, "it says which server wants a key")
    check(trained() == 1, "and trains once given the key")

    print("- VLM_API_KEY already set")
    r = run([TRAIN, *TAIL], VLM_URL=f"http://{BARE}/v1", VLM_API_KEY=KEY)
    check("wants an API key" not in r.stdout and "Found your server at" in r.stdout and trained() == 1, "no question, it just works")

    print("- Enter at the key question skips the vision model")
    r = run([TRAIN, BARE, ""])
    check(r.returncode == 0 and "Traceback" not in r.stdout + r.stderr, "no crash")
    check("Testing that the model accepts images" not in r.stdout, "the vision step is skipped")

    print("- an address that cannot be reached asks again")
    r = run([TRAIN, "127.0.0.1:1", BARE, KEY, *TAIL])
    check("Couldn't reach http://127.0.0.1:1/v1" in r.stdout and "try again" in r.stdout, "a bad address is explained")
    check(trained() == 1, "and the next address works")
    print("ALL OK")
finally:
    srv.shutdown()
    shutil.rmtree(W, ignore_errors=True)
