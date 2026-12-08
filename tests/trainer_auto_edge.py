#!/usr/bin/env python3
"""Edge cases for `trainer.py auto` found in review. Each of these was wrong before:

  - a video is never paired with another folder's script just because the names match
    (nearest-folder guessing paired Videos/A/x.mp4 with Videos/B/x.funscript);
  - parallel folders (Videos/A/x.mp4 and Scripts/A/x.funscript) are matched by their folder names;
  - one script is never shared by videos in different folders (the same scene in two formats, in one folder, is fine);
  - names with accents match even when a network share stores them in the other Unicode form;
  - a script that runs far past the end of its video is not trained on (and is listed);
  - analyses saved by older versions (no "complete" flag) count as finished: not retrained, and included in a
    paused/exported library;
  - a failed last video, with only unfinished training on disk, does not end the run with a bogus model error.
Needs python3 + ffmpeg. TRAINER_PY can point at another trainer.py to compare.
"""
import argparse
import contextlib
import importlib.util
import io
import json
import os
import random
import subprocess
import sys
import tempfile
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get("TRAINER_PY") or os.path.join(HERE, "..", "trainer", "trainer.py")
spec = importlib.util.spec_from_file_location("trainer_under_test", SRC)
T = importlib.util.module_from_spec(spec)
spec.loader.exec_module(T)


def new():
    return tempfile.mkdtemp(prefix="edge_")


def script(path, seed, secs=60):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    rnd, t, up, acts = random.Random(seed), 0, True, []
    while t < secs * 1000:
        t += rnd.uniform(200, 600)
        acts.append({"at": int(t), "pos": rnd.uniform(70, 98) if up else rnd.uniform(5, 45)}); up = not up
    with open(path, "w") as f:
        json.dump({"version": "1.0", "actions": acts}, f)


def video(path, secs=60):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c=red:s=160x120:d={secs}",
                    "-pix_fmt", "yuv420p", path], check=True)


def touch(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "wb").write(b"x")


def scan(d):
    r = T.scan_pairs([d])
    pairs, unpaired = r[0], r[1]
    return {os.path.relpath(v, d): os.path.relpath(s, d) for v, s in pairs}, {os.path.relpath(v, d) for v, _ in unpaired}


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond and not os.environ.get("KEEP_GOING"):      # KEEP_GOING=1 lists every failure (to compare versions)
        raise SystemExit(1)


# ---- pairing
D = new()
touch(f"{D}/V/A/x.mp4"); script(f"{D}/S/A/x.funscript", 1); script(f"{D}/V/B/x.funscript", 2)
pairs, left = scan(D)
check(pairs == {"V/A/x.mp4": "S/A/x.funscript"}, f"A's own parallel script wins over B's nearer one: {pairs}")

D = new()
touch(f"{D}/V/A/x.mp4"); touch(f"{D}/V/B/x.mp4"); script(f"{D}/S/A/x.funscript", 1); script(f"{D}/S/B/x.funscript", 2)
pairs, left = scan(D)
check(pairs == {"V/A/x.mp4": "S/A/x.funscript", "V/B/x.mp4": "S/B/x.funscript"} and not left, "parallel Videos/ and Scripts/ trees match by folder name")

D = new()
touch(f"{D}/V/A/x.mp4"); touch(f"{D}/V/B/x.mp4"); script(f"{D}/S/A/x.funscript", 1)
pairs, left = scan(D)
check(pairs == {"V/A/x.mp4": "S/A/x.funscript"} and left == {"V/B/x.mp4"}, "a script is not also given to the other creator's same-named video")

D = new()
touch(f"{D}/V/x.mp4"); touch(f"{D}/W/x.mp4"); script(f"{D}/S/x.funscript", 1)
pairs, left = scan(D)
check(pairs == {} and left == {"V/x.mp4", "W/x.mp4"}, "one script, two videos with no folder evidence: neither is guessed")

D = new()
touch(f"{D}/V/x.mp4"); touch(f"{D}/V/x.mkv"); script(f"{D}/V/x.funscript", 1)
pairs, left = scan(D)
check(len(pairs) == 2 and not left, "the same scene in two formats in one folder still shares its script")

D = new()
touch(f"{D}/Videos/solo.mp4"); script(f"{D}/Scripts/solo.funscript", 1)
check(scan(D)[0] == {"Videos/solo.mp4": "Scripts/solo.funscript"}, "a unique name still pairs across unrelated folders")

D = new()
nfc = "Café scène"
touch(f"{D}/{nfc}.mp4"); script(f"{D}/{unicodedata.normalize('NFD', nfc)}.funscript", 3)
check(len(scan(D)[0]) == 1, "accented names match in either Unicode form")

# ---- script far longer than its video
D = new()
video(f"{D}/a/short.mp4", 20); script(f"{D}/a/short.funscript", 1, 120)
video(f"{D}/a/fine.mp4", 60); script(f"{D}/a/fine.funscript", 2, 58)
args = argparse.Namespace(cache=new(), out=os.path.join(new(), "lib.json"), taste=None, max_motifs=60, model="m", api_key="",
                          timeout=5, limit=0, verbose=False, no_build=True, vlm_url="")
trained = []
T.analyze = lambda a, v, s: trained.append(os.path.basename(v)) or None
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    T.auto_pass(args, [D])
rep = open(os.path.join(args.cache, "unpaired.txt")).read()
check(trained == ["fine.mp4"], f"only the video whose script fits was trained: {trained}")
check("short.mp4" in rep and "past the end of the video" in rep and "1 with a script" in buf.getvalue(), "the long script is listed with the reason")

# ---- analyses from older versions have no "complete" flag
D = new(); cache = new()
for i, name in enumerate(["old1", "old2"]):
    script(f"{D}/{name}.funscript", 10 + i, 40); touch(f"{D}/{name}.mp4")
    pts = T.load_funscript(f"{D}/{name}.funscript")
    wins = [{"start": float(k * 10), "end": float(k * 10 + 10), "act": "blowjob", "confidence": 0.9, "notes": "", "source": "vlm",
             "features": T.window_features(T.extrema(pts), k * 10000, k * 10000 + 10000),
             "strokes": [[int(a), round(p, 1)] for a, p in T.slice_points(T.extrema(pts), k * 10000, k * 10000 + 10000)]} for k in range(5)]
    json.dump({"video": f"{D}/{name}.mp4", "script": f"{D}/{name}.funscript", "source_id": name, "window": 10.0,
               "labels": ["blowjob"], "windows": wins}, open(f"{cache}/{name}.analysis.json", "w"))     # no "fingerprint", no "complete"
idx = T.trained_index(cache)
check(len(idx) == 2 and all(done for _, done in idx.values()), "old analyses count as finished")
args = argparse.Namespace(cache=cache, out=os.path.join(new(), "lib.json"), taste=None, max_motifs=60, model="m", api_key="",
                          timeout=5, limit=0, verbose=False, no_build=False, vlm_url="")
trained.clear()
with contextlib.redirect_stdout(io.StringIO()) as o:
    T.auto_pass(args, [D])
check(trained == [], "...so they are not trained again")
check(T.save_and_export(args) is not None and json.load(open(args.out))["sources"] == 2, "...and a Pause exports them")

# ---- last video fails, only unfinished training on disk
D = new(); cache = new()
touch(f"{D}/e.mp4"); script(f"{D}/e.funscript", 9)
json.dump({"video": "/x/old.mp4", "source_id": "old", "fingerprint": "abc", "complete": False, "windows": []},
          open(f"{cache}/old.analysis.json", "w"))
args = argparse.Namespace(cache=cache, out=os.path.join(cache, "lib.json"), taste=None, max_motifs=60, model="m", api_key="",
                          timeout=5, limit=0, verbose=False, no_build=False, vlm_url="")


def boom(*a, **k):
    raise RuntimeError("boom")


T.analyze = boom
try:
    with contextlib.redirect_stdout(io.StringIO()):
        T.auto_pass(args, [D])
    check(True, "nothing finished to build from: the run ends normally")
except SystemExit as e:
    check(False, f"nothing finished to build from: the run ended with SystemExit({e.code!r})")
print("\nall auto edge-case checks passed")
