#!/usr/bin/env python3
"""Guided mode (Train.bat / train.command) searches the whole folder you give it.

  - one top folder; videos and scripts in different sub-folders (same name) are paired;
  - a video whose script sits next to it, a script in a parallel folder, a deep folder, `name.mp4.funscript`;
  - hidden folders, #recycle and ._ files are ignored; a video with no script (or two equally near ones) is left out
    and listed in handy_cache/unpaired.txt, without stopping the rest;
  - it says what it found in one summary instead of listing every file (when there are many);
  - the second run asks the model nothing (already trained, recognised by what the script does);
  - a new pair added later is the only one trained.
Needs python3 + ffmpeg.
"""
from mock_contacts import evidence
import http.server
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
state = {"calls": 0}


class VLM(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self._send({"data": [{"id": "vision-model"}]})

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = "".join(c.get("text", "") for m in b["messages"] for c in (m["content"] if isinstance(m["content"], list) else [{"text": m["content"]}]))
        if "connection test" in text:
            return self._send({"choices": [{"message": {"content": '{"ok": true}'}}]})
        state["calls"] += 1
        self._send({"choices": [{"message": {"content": json.dumps(
            {"act": "blowjob", **evidence(b, "blowjob"), "position": "x", "who_moves": "her", "movement": "m", "correspondence": "c", "confidence": 0.9})}}]})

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
URL = f"http://127.0.0.1:{srv.server_address[1]}/v1"
W = tempfile.mkdtemp()
ROOT = os.path.join(W, "handy-adaptive")
shutil.copytree(os.path.join(HERE, "..", "trainer"), os.path.join(ROOT, "trainer"))
T = os.path.join(ROOT, "trainer", "trainer.py")
CACHE = os.path.join(ROOT, "handy_cache")
LIB = os.path.join(W, "My Library")                        # a name with a space, as on a real PC
ENV = {**os.environ, "VLM_URL": URL, "PYTHONUNBUFFERED": "1"}


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        print(LAST[0] if LAST else "")
        raise SystemExit(1)


def video(path, color="red", secs=40):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c={color}:s=160x120:d={secs}",
                    "-pix_fmt", "yuv420p", path], check=True)


def script(path, seed, secs=40):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    rnd, t, up, acts = random.Random(seed), 0, True, []
    while t < secs * 1000:
        t += rnd.uniform(200, 600)
        acts.append({"at": int(t), "pos": rnd.uniform(70, 98) if up else rnd.uniform(5, 45)}); up = not up
    with open(path, "w") as f:
        json.dump({"version": "1.0", "actions": acts}, f)


LAST = []


def guided(folder, extra_answers=()):
    """Run guided mode. Answers: folder, model (only one: Enter), add acts? n, [flagged acts? n], detail 1 (normal),
    review page? n, build now? n. Extra answers are harmless: a question that is not asked never reads them."""
    answers = "\n".join([folder, "", "n", "n", "1", "n", "n", *extra_answers]) + "\n"
    before = state["calls"]
    r = subprocess.run([sys.executable, T], input=answers, capture_output=True, text=True, env=ENV, timeout=300)
    LAST[:] = [r.stdout + r.stderr]
    return state["calls"] - before, r.stdout, r.returncode


def analyses():
    return [f for f in os.listdir(CACHE) if f.endswith(".analysis.json")] if os.path.isdir(CACHE) else []


try:
    P = lambda *a: os.path.join(LIB, *a)
    # script next to its video; script in a parallel folder; a deep folder with different capitals; name.mp4.funscript
    video(P("Creator A", "same.mp4"), "red");                    script(P("Creator A", "same.funscript"), 1)
    video(P("Videos", "Creator B", "split.mp4"), "blue");        script(P("Scripts", "Creator B", "split.funscript"), 2)
    video(P("Videos", "deep", "more", "Caps.MP4"), "green");     script(P("Scripts", "2", "caps.FunScript"), 3)
    video(P("misc", "dotted.mkv"), "yellow");                    script(P("misc", "dotted.mkv.funscript"), 4)
    # left alone
    video(P("Creator A", "._same.mp4"), "red", 2)
    video(P("#recycle", "old.mp4"), "red", 2);                   script(P("#recycle", "old.funscript"), 9)
    video(P(".hidden", "h.mp4"), "red", 2);                      script(P(".hidden", "h.funscript"), 8)
    video(P("Creator A", "noscript.mp4"), "red", 2)
    video(P("x", "twin.mp4"), "red", 2)
    script(P("x1", "twin.funscript"), 6); script(P("x2", "twin.funscript"), 7)

    calls, out, rc = guided(LIB)
    check(rc == 0, "guided mode finishes")
    check("Folder with your videos and scripts" in out and "Every folder inside it is searched" in out, "it asks for the top folder and says sub-folders are searched")
    check("Found 6 video(s)" in out and "4 with a script" in out and "2 left out" in out, "one summary of what was found")
    check(os.path.join("Videos", "Creator B", "split.mp4") in out and os.path.join("Scripts", "Creator B", "split.funscript") in out,
          "a small library shows each pair, with the folder it was found in")
    check(len(analyses()) == 4, f"all four pairs were trained, wherever they were ({len(analyses())} analyses)")
    check(calls > 0, "the vision model was asked")
    check("old.mp4" not in out and "h.mp4" not in out and "._same" not in out, "recycle bin, hidden folders and ._ files are ignored")
    rep = open(os.path.join(CACHE, "unpaired.txt"), encoding="utf-8").read()
    check("noscript.mp4" in rep and "twin.mp4" in rep, "videos with no clear script are left out and listed in unpaired.txt")
    check("unpaired.txt" in out, "and it says where the list is")

    calls, out, rc = guided(LIB)
    check(rc == 0 and calls == 0, f"the second run asks the model nothing ({calls} requests)")
    check("4 already trained" in out and "Everything in this folder is already trained" in out, "it says everything is already trained")
    check(len(analyses()) == 4, "and trains nothing twice")

    # a moved copy is still recognised by its script
    os.makedirs(P("moved"), exist_ok=True)
    shutil.copy(P("Videos", "Creator B", "split.mp4"), P("moved", "renamed.mp4"))
    shutil.copy(P("Scripts", "Creator B", "split.funscript"), P("moved", "renamed.funscript"))
    calls, out, rc = guided(LIB)
    check(calls == 0 and len(analyses()) == 4, "a renamed copy of a trained pair is not trained again")

    # only the new pair is trained
    video(P("Creator C", "fresh.mp4"), "white"); script(P("Creator C", "fresh.funscript"), 11)
    calls, out, rc = guided(LIB)
    check(len(analyses()) == 5 and calls > 0, "a new pair added in a new folder is trained")
    check("1 to train" in out, "and it is the only one")

    # many videos: one summary, not a list of everything
    big = os.path.join(W, "Big")
    for i in range(14):
        video(os.path.join(big, f"d{i % 3}", f"v{i}.mp4"), "gray", 2)
        script(os.path.join(big, f"s{i % 3}", f"v{i}.funscript"), 100 + i, 2)
    r = subprocess.run([sys.executable, T], input="\n".join([big, "", "n", "n", "1", "n", "n"]) + "\n", capture_output=True, text=True,
                       env=ENV, timeout=300)
    LAST[:] = [r.stdout + r.stderr]
    check("Found 14 video(s)" in r.stdout and "v7.mp4  +" not in r.stdout.split("Step 2/5")[0],
          "with many videos it does not list every pair first")

    # nothing there: it explains and asks again
    empty = os.path.join(W, "Empty"); os.makedirs(empty)
    r = subprocess.run([sys.executable, T], input="\n".join([empty, LIB, "", "n", "n", "1", "n", "n"]) + "\n", capture_output=True, text=True,
                       env=ENV, timeout=300)
    LAST[:] = [r.stdout + r.stderr]
    check("No videos" in r.stdout and "or the folders inside it" in r.stdout, "an empty folder is explained, then it asks again")

    # a script far longer than its video is left out, not trained
    long_ = os.path.join(W, "Long")
    video(os.path.join(long_, "a", "short.mp4"), "purple", 10)
    script(os.path.join(long_, "b", "short.funscript"), 77, 200)
    r = subprocess.run([sys.executable, T], input="\n".join([long_, LIB, "", "n", "n", "1", "n", "n"]) + "\n", capture_output=True, text=True,
                       env=ENV, timeout=300)
    LAST[:] = [r.stdout + r.stderr]
    first = r.stdout.split("Step 2/5")[0]
    check("past the end of the video" in first and "No usable pairs" in first,
          "a script much longer than its video is not used, and it asks for a folder again")
    # Windows: ffprobe/ffmpeg printed a byte the PC's text encoding (cp1252) cannot read, and the length check crashed
    # with "expected string or bytes-like object, got NoneType". Fake tools that print such a byte must not crash it.
    import importlib.util
    spec = importlib.util.spec_from_file_location("trainer_under_test", T)
    tr = importlib.util.module_from_spec(spec); spec.loader.exec_module(tr)
    fake = os.path.join(W, "fakebin"); os.makedirs(fake)
    with open(os.path.join(fake, "ffmpeg"), "w") as f:
        f.write("#!/bin/sh\nprintf 'bad \\220 byte\\n  Duration: 00:02:03.50, start: 0\\n' >&2\nexit 1\n")
    os.chmod(os.path.join(fake, "ffmpeg"), 0o755)
    old_path = os.environ["PATH"]
    try:
        os.environ["PATH"] = fake                              # no ffprobe: the ffmpeg "Duration:" line is used
        got = tr.video_seconds("x.mp4")
        check(got == 123.5, f"ffmpeg's Duration line is read even when its output has an unreadable byte ({got})")
        with open(os.path.join(fake, "ffprobe"), "w") as f:
            f.write("#!/bin/sh\nprintf '\\220\\n'\nexit 0\n")
        os.chmod(os.path.join(fake, "ffprobe"), 0o755)
        got = tr.video_seconds("x.mp4")
        check(got == 123.5, f"ffprobe output that is only an unreadable byte falls back to ffmpeg ({got})")
        check(tr.script_overrun("x.mp4", os.path.join(W, "nope.funscript")) == 0, "a missing script is not an error")
    finally:
        os.environ["PATH"] = old_path

    # the length check only runs for pairs still to train (it is slow over a network share)
    probe = ("import importlib.util,sys,io;spec=importlib.util.spec_from_file_location('t',sys.argv[1]);"
             "t=importlib.util.module_from_spec(spec);spec.loader.exec_module(t);n=[];orig=t.video_seconds;"
             "t.video_seconds=lambda p:(n.append(p),orig(p))[1];sys.stdin=io.StringIO(sys.argv[2]+'\\n'+'\\n'*3+'n\\n1\\nn\\nn\\n');"
             "t.wizard();print('LENGTH_CHECKS',len(n))")
    r = subprocess.run([sys.executable, "-c", probe, T, LIB], capture_output=True, text=True, env=ENV, timeout=300)
    check("LENGTH_CHECKS 0" in r.stdout and "Checking" not in r.stdout, "trained pairs are not length-checked again")
    video(P("Creator D", "newer.mp4"), "orange"); script(P("Creator D", "newer.funscript"), 12)
    r = subprocess.run([sys.executable, "-c", probe, T, LIB], capture_output=True, text=True, env=ENV, timeout=300)
    check("Checking 1 script(s)" in r.stdout and "LENGTH_CHECKS 1" in r.stdout, "only the new pair is length-checked")
    print("ALL OK")
finally:
    srv.shutdown()
    shutil.rmtree(W, ignore_errors=True)
