#!/usr/bin/env python3
"""`trainer.py auto`: train on a whole library (as the Docker container does).

Checks that it
  - searches every sub-folder, and finds a script in a DIFFERENT folder from its video (same name, any capitals,
    or `name.mp4.funscript`);
  - ignores macOS ._ files, #recycle and hidden folders;
  - leaves unpaired / ambiguous videos out and says where they're listed;
  - does not list every pair it found (one summary, then one progress line per video it trains);
  - recognises a video by what its script does, so a renamed or moved copy is not trained twice;
  - trains nothing, and asks the vision model nothing, when run again;
  - trains only the NEW videos after more are added;
  - stops cleanly on SIGTERM (`docker stop`), keeps what was done, and carries on at the next run;
  - re-applies a labels CSV you saved after training, without asking the model again;
  - builds the motion library, and a read-only share is enough.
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
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TRAINER = os.path.join(HERE, "..", "trainer", "trainer.py")
calls = {"n": 0, "delay": 0.0}


class VLM(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = json.dumps(b)
        if "connection test" not in text:
            calls["n"] += 1
            time.sleep(calls["delay"])
        m = re.search(r"from (\d+)(?:\.\d+)?s to", text)
        act = "blowjob" if m and int(m.group(1)) < 30 else "handjob"
        out = json.dumps({"choices": [{"message": {"content": json.dumps(
            {"act": act, **evidence(b, act), "position": "x", "who_moves": "her", "movement": "m", "correspondence": "c", "confidence": 0.9})}}]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(out)

    def log_message(self, *a):
        pass


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, *a):          # the trainer is killed mid-request on purpose in one check
        pass


srv = Server(("127.0.0.1", 0), VLM)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/v1"
W = tempfile.mkdtemp()
DATA, CONFIG = os.path.join(W, "Private"), os.path.join(W, "config")
CACHE, OUT = os.path.join(CONFIG, "handy_cache"), os.path.join(CONFIG, "motion_library.json")
ENV = {**os.environ, "HANDY_CACHE": CACHE, "HANDY_OUT": OUT, "VLM_URL": URL, "VLM_MODEL": "m"}


def video(path, color="red", secs=60):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c={color}:s=160x120:d={secs}",
                    "-pix_fmt", "yuv420p", path], check=True)


def script(path, seed, secs=60):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    rnd, t, up, acts = random.Random(seed), 0, True, []
    while t < secs * 1000:
        t += rnd.uniform(200, 600)
        acts.append({"at": int(t), "pos": rnd.uniform(70, 98) if up else rnd.uniform(5, 45)}); up = not up
    with open(path, "w") as f:
        json.dump({"version": "1.0", "actions": acts}, f)


def auto(*extra):
    before = calls["n"]
    r = subprocess.run([sys.executable, TRAINER, "auto", DATA, *extra], capture_output=True, text=True, env=ENV)
    if r.returncode:
        print(r.stdout, r.stderr); raise SystemExit("trainer failed")
    return calls["n"] - before, r.stdout


def analyses():
    return [f for f in os.listdir(CACHE) if f.endswith(".analysis.json")] if os.path.isdir(CACHE) else []


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        raise SystemExit(1)


try:
    P = lambda *a: os.path.join(DATA, *a)
    # same folder; script in another folder; capitals differ; name.mp4.funscript; a deep folder
    video(P("a", "same.mp4"), "red");               script(P("a", "same.funscript"), 1)
    video(P("movies", "split.mp4"), "blue");        script(P("scripts", "split.funscript"), 2)
    video(P("movies", "deep", "Caps.MP4"), "green"); script(P("scripts", "2", "caps.FunScript"), 3)
    video(P("b", "dotted.mkv"), "yellow");          script(P("b", "dotted.mkv.funscript"), 4)
    # things that must be left alone
    video(P("a", "._same.mp4"), "red", 2)                                   # macOS junk next to a real video
    video(P("#recycle", "old.mp4"), "red", 2);      script(P("#recycle", "old.funscript"), 9)
    video(P(".hidden", "h.mp4"), "red", 2);         script(P(".hidden", "h.funscript"), 8)
    video(P("a", "noscript.mp4"), "red", 2)                                 # no script anywhere
    video(P("x", "twin.mp4"), "red", 2)                                     # two equally near scripts
    script(P("x1", "twin.funscript"), 6); script(P("x2", "twin.funscript"), 7)

    n1, out1 = auto("--vlm-url", URL, "--model", "m")
    check(len(analyses()) == 4, f"the four real pairs were trained, junk ignored ({len(analyses())} analyses)")
    check("Found 6 video(s)" in out1 and "4 with a script" in out1 and "2 left out" in out1, "one summary of what was found")
    check("0 already trained" in out1 and "4 to train" in out1, "the summary says what will be trained")
    check(not re.search(r"(same|split|dotted)\.(mp4|mkv)\s*\+", out1) and "asking VLM" not in out1,
          "it does not print every pair or every slice")
    check(len(re.findall(r"^\[\d/4\] ", out1, re.M)) == 4, "one progress line per video trained")
    un = open(os.path.join(CACHE, "unpaired.txt")).read()
    check("noscript.mp4" in un and "twin.mp4" in un and "old.mp4" not in un, "videos without a usable script are listed in a file")
    check(os.path.exists(OUT), "the motion library was built")
    lib = json.load(open(OUT))
    check(lib["sources"] == 4 and {"blowjob", "handjob"} <= set(lib["acts"]), "built from all four videos")
    check(n1 > 0, f"the vision model was asked ({n1} calls)")

    n2, out2 = auto("--vlm-url", URL, "--model", "m")
    check(n2 == 0 and "4 already trained" in out2 and "0 to train" in out2 and "Nothing new to train" in out2,
          "running again trains nothing and asks the model nothing")
    check(not re.search(r"^\[\d+/\d+\]", out2, re.M), "...and shows no progress lines")

    # a new pair (script in yet another folder), and a COPY of an existing script under a new name
    video(P("new", "fresh.mp4"), "white");          script(P("elsewhere", "fresh.funscript"), 5)
    shutil.copy(P("a", "same.funscript"), P("a", "copy.funscript")); video(P("a", "copy.mp4"), "gray")
    n3, out3 = auto("--vlm-url", URL, "--model", "m")
    check("1 to train" in out3 and "1 duplicate" in out3 and len(analyses()) == 5,
          "only the new video is trained; a copy of an old script is not trained again")
    check(0 < n3 < n1, f"only the new video used the model ({n3} calls)")

    # you corrected labels afterwards: applied again, without new model questions
    time.sleep(1.1)
    shutil.copy(os.path.join(HERE, "fixtures", "clip.labels.csv"), P("movies", "split.labels.csv"))
    n4, out4 = auto("--vlm-url", URL, "--model", "m")
    check("1 to train" in out4 and n4 == 0, "a newer labels CSV is applied again without asking the model")
    n5, out5 = auto("--vlm-url", URL, "--model", "m")
    check("Nothing new to train" in out5, "...and only once")

    # --limit
    for i in range(3):
        video(P("batch", f"v{i}.mp4"), "red", 20); script(P("batch2", f"v{i}.funscript"), 20 + i, 20)
    _, out6 = auto("--vlm-url", URL, "--model", "m", "--limit", "2")
    check("3 to train" in out6 and "Training 2 this time" in out6 and len(analyses()) == 7, "--limit trains only part of it")
    auto("--vlm-url", URL, "--model", "m")
    check(len(analyses()) == 8, "the rest follow next run")

    # stop it part-way (docker stop = SIGTERM): saved, clean exit, and the next run carries on
    shutil.rmtree(DATA); shutil.rmtree(CONFIG)
    video(P("q", "slow.mp4"), "red", 60); script(P("q", "slow.funscript"), 11)
    calls["delay"] = 0.4
    p = subprocess.Popen([sys.executable, TRAINER, "auto", DATA, "--vlm-url", URL, "--model", "m"],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=ENV)
    base, t0 = calls["n"], time.time()
    while calls["n"] < base + 2 and time.time() - t0 < 30:
        time.sleep(0.1)
    p.send_signal(signal.SIGTERM)
    out7 = p.communicate(timeout=30)[0]
    check(p.returncode == 0 and "Stopped" in out7, "SIGTERM stops cleanly")
    part = json.load(open(os.path.join(CACHE, "slow.analysis.json")))
    check(part["complete"] is False and 0 < len(part["windows"]) < 6, f"progress was saved ({len(part['windows'])} slices)")
    calls["delay"] = 0
    n8, out8 = auto("--vlm-url", URL, "--model", "m")
    check("1 to train" in out8 and 0 < n8 < 6 and json.load(open(os.path.join(CACHE, "slow.analysis.json")))["complete"],
          f"the next run finishes it ({n8} model calls for the rest)")

    # a read-only share is enough
    for dp, dns, fns in os.walk(DATA):
        for x in dns + fns:
            os.chmod(os.path.join(dp, x), 0o555 if x in dns else 0o444)
    if os.geteuid() != 0:
        n9, out9 = auto("--vlm-url", URL, "--model", "m")
        check("Nothing new to train" in out9, "works on a read-only share")
    print("\nall trainer auto checks passed")
finally:
    for dp, dns, fns in os.walk(W):
        for x in dns:
            try: os.chmod(os.path.join(dp, x), 0o755)
            except OSError: pass
    shutil.rmtree(W, ignore_errors=True)
