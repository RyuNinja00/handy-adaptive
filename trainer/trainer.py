#!/usr/bin/env python3
"""
Handy Adaptive trainer — turns (video, .funscript) pairs into a motion library
the SillyTavern extension uses to improvise act-appropriate movement.

Pipeline
  1. analyze : split the script into windows, measure how the stroker moves in
               each one, grab frames from the video, and ask a local vision
               model what act is happening and how the performers' movement
               maps onto the strokes. Writes a cache + an editable review CSV.
  2. (you)   : correct the review CSV and save it as <video>.labels.csv
  3. build   : merge all analyses into motion_library.json (per-act statistics,
               plain-language descriptions and short motion "motifs").
  4. import motion_library.json in the extension settings.

Only needs Python 3.9+ and ffmpeg. The vision model is any OpenAI-compatible
endpoint (Ollama, LM Studio, llama.cpp server, vLLM, ...). Everything runs
locally unless you point --vlm-url at a cloud service.
"""
import argparse
import base64
import contextlib
import csv
import glob
import hashlib
import http.server
import io
import json
import math
import os
import random
import re
import shutil
import signal
import tempfile
import unicodedata
import statistics as st
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

# One place for your training, whichever way you run the trainer (guided mode or commands, from any folder)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# (HANDY_CACHE / HANDY_OUT let a Docker container keep both on a mounted volume)
DEFAULT_CACHE = os.environ.get("HANDY_CACHE") or os.path.join(ROOT, "handy_cache")
DEFAULT_OUT = os.environ.get("HANDY_OUT") or os.path.join(ROOT, "motion_library.json")

# Built-in acts with starter descriptions. The vision model is given each act's description, so it judges
# by meaning, not just the name. Your own acts and edits are saved in <training folder>/acts.json.
BUILTIN_ACTS = {
    "blowjob": "Oral sex: mouth around the shaft, head moving up and down it.",
    "deepthroat": "Oral sex taking the whole length: lips reach the base.",
    "handjob": "Stroking the shaft with one or both hands.",
    "titjob": "The shaft between the breasts, stroked by moving them or the body.",
    "footjob": "Stroking with the feet.",
    "oral_manual": "Mouth and hand both actively contribute simultaneously. A resting hand does not count.",
    "spooning": "Intercourse with both lying on their sides facing the same direction.",
    "prone": "Rear-entry intercourse with the receiving partner lying face down, torso supported on the surface.",
    "seated": "Intercourse with both partners upright, one seated in the other's lap.",
    "intercourse": "Intercourse is visible but the specific position cannot be established.",
    "cowgirl": "Intercourse with the partner on top, facing him, moving her hips.",
    "reverse_cowgirl": "Intercourse with the partner on top, facing away from him.",
    "missionary": "Intercourse facing each other, him on top or between her legs.",
    "doggy": "Intercourse from behind.",
    "standing": "Intercourse while standing.",
    "teasing": "Light touching, kissing or licking without steady stroking; lots of pauses.",
    "other": "Nothing in the list fits, or nothing sexual is happening.",
}
DEFAULT_LABELS = list(BUILTIN_ACTS)
IGNORE_DEFAULT = {"other", "none", "idle", "unknown", ""}
VIDEO_EXT = (".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".wmv")


# ----------------------------------------------------------------- funscript
def load_funscript(path):
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    acts = sorted(
        ({"at": int(a["at"]), "pos": float(a["pos"])} for a in data.get("actions", [])),
        key=lambda a: a["at"],
    )
    rng = float(data.get("range", 100) or 100)
    inv = bool(data.get("inverted", False))
    out, last_at = [], None
    for a in acts:
        p = max(0.0, min(100.0, a["pos"] * 100.0 / rng))
        if inv:
            p = 100.0 - p
        if a["at"] == last_at:
            out[-1] = (a["at"], p)
        else:
            out.append((a["at"], p))
        last_at = a["at"]
    return out


def extrema(points):
    """Reduce a script to turning points (stroke ends) and hold endpoints."""
    if len(points) < 3:
        return list(points)
    out, prev_dir = [points[0]], None
    for i in range(1, len(points)):
        d = points[i][1] - points[i - 1][1]
        dirn = (d > 0.5) - (d < -0.5)
        if prev_dir is not None and dirn != prev_dir and out[-1] != points[i - 1]:
            out.append(points[i - 1])
        prev_dir = dirn
    if out[-1] != points[-1]:
        out.append(points[-1])
    return out


def slice_points(ext, start_ms, end_ms):
    return [p for p in ext if start_ms <= p[0] <= end_ms]


# ----------------------------------------------------------------- features
def features(ext, start_ms, end_ms, min_moves=2):
    """Describe how the device moves over a span of turning points."""
    total = max(1.0, (end_ms - start_ms) / 1000.0)
    moves, ups, downs, pause_ms = [], [], [], 0.0
    hold_ms, hold_pos = 0.0, 0.0
    for (t0, p0), (t1, p1) in zip(ext, ext[1:]):
        dt, dp = t1 - t0, p1 - p0
        if dt <= 0:
            continue
        if abs(dp) < 5:
            if dt > 250:
                pause_ms += dt
                if dt > hold_ms:
                    hold_ms, hold_pos = dt, (p0 + p1) / 2
            continue
        moves.append((dt, abs(dp), (p0 + p1) / 2, max(p0, p1), min(p0, p1)))
        (ups if dp > 0 else downs).append(dt)
    if len(moves) < min_moves:
        return None
    durs = [m[0] for m in moves]
    amps = [m[1] for m in moves]
    move_s = sum(durs) / 1000.0
    w = sum(durs)
    center = sum(m[2] * m[0] for m in moves) / w
    half = len(moves) // 2
    r1 = (half / 2) / max(0.001, sum(durs[:half]) / 1000.0) if half else 0
    r2 = ((len(moves) - half) / 2) / max(0.001, sum(durs[half:]) / 1000.0)
    return {
        "seconds": round(total, 2),
        "rate": round((len(moves) / 2) / max(0.001, move_s), 3),         # full strokes / s while moving
        "amp": round(st.mean(amps), 2),
        "amp_std": round(st.pstdev(amps), 2),
        "center": round(center, 2),                                        # 100 = tip/top, 0 = base
        "top": round(st.mean(m[3] for m in moves), 2),
        "bottom": round(st.mean(m[4] for m in moves), 2),
        "irregularity": round(st.pstdev(durs) / max(1.0, st.mean(durs)), 3),
        "asym": round((st.mean(ups) / st.mean(downs)) if ups and downs else 1.0, 3),  # up-stroke time / down-stroke time
        "velocity": round(st.mean(a / (d / 1000.0) for d, a, *_ in moves), 1),  # %/s
        "pause_frac": round(min(1.0, pause_ms / 1000.0 / total), 3),
        "hold_s": round(hold_ms / 1000.0, 2),            # the longest hold (a gag at the base, a pause at the tip)
        "hold_pos": round(hold_pos, 1),
        "trend": round((r2 - r1) / max(0.1, (r1 + r2) / 2), 3) if half else 0.0,
    }


def pos_at(ext, t):
    if t <= ext[0][0]:
        return ext[0][1]
    for (t0, p0), (t1, p1) in zip(ext, ext[1:]):
        if t0 <= t <= t1:
            return p0 if t1 == t0 else p0 + (p1 - p0) * (t - t0) / (t1 - t0)
    return ext[-1][1]


def hold_features(seconds, lo, hi):
    c = (lo + hi) / 2
    return {"hold": True, "seconds": round(seconds, 2), "rate": 0.0, "amp": 0.0, "amp_std": 0.0, "center": round(c, 2),
            "top": round(hi, 2), "bottom": round(lo, 2), "irregularity": 0.0, "asym": 1.0, "velocity": 0.0,
            "pause_frac": 1.0, "trend": 0.0}


def window_features(ext, s_ms, e_ms):
    """Motion in one analysis slice. Strokes that cross the slice's edges count too (so short slices work),
    and a brief hold (e.g. still at the base for a few seconds) is described as a hold instead of 'idle'."""
    before = [p for p in ext if p[0] < s_ms][-1:]
    after = [p for p in ext if p[0] > e_ms][:1]
    f = features(before + slice_points(ext, s_ms, e_ms) + after, s_ms, e_ms)
    if f:
        return f
    if not before or not after or after[0][0] - before[0][0] > 12000:   # long stillness: nothing happening
        return None
    pos = [pos_at(ext, t) for t in range(int(s_ms), int(e_ms) + 1, 100)]
    if max(pos) - min(pos) < 8:
        return hold_features((e_ms - s_ms) / 1000.0, min(pos), max(pos))
    # a slice with a single movement (e.g. the end of a hold, then the pull back up) is still motion
    return features(before + slice_points(ext, s_ms, e_ms) + after, s_ms, e_ms, min_moves=1)


def describe(f):
    """Plain-language description of a feature dict (for prompts and humans)."""
    if not f:
        return "almost no movement"
    if f.get("hold"):
        zone = "at the base" if f["center"] < 35 else "near the tip" if f["center"] > 65 else "in the middle"
        return f"holds still {zone} (position {f['center']:.0f}) for {f['seconds']:.1f} s, no strokes"
    speed = ("very slow" if f["rate"] < 0.7 else "slow" if f["rate"] < 1.3 else
             "moderate" if f["rate"] < 2.2 else "fast" if f["rate"] < 3.2 else "very fast")
    length = ("tiny" if f["amp"] < 20 else "short" if f["amp"] < 40 else
              "medium" if f["amp"] < 65 else "long" if f["amp"] < 85 else "full-length")
    zone = ("near the tip" if f["center"] > 65 else "near the base" if f["center"] < 35 else "around the middle")
    bits = [f"{speed} ({f['rate']:.1f} strokes/s), {length} strokes {zone} (range ~{f['bottom']:.0f}-{f['top']:.0f})"]
    bits.append("irregular, organic rhythm" if f["irregularity"] > 0.35 else
                "somewhat varied rhythm" if f["irregularity"] > 0.18 else "very steady rhythm")
    if f["asym"] > 1.3:
        bits.append("slow on the way up, quick on the way down")
    elif f["asym"] < 0.77:
        bits.append("quick on the way up, slow on the way down")
    if f.get("hold_s", 0) >= 1.0:
        hz = "at the base" if f["hold_pos"] < 35 else "near the tip" if f["hold_pos"] > 65 else "in the middle"
        bits.append(f"holds still {hz} for {f['hold_s']:.1f} s")
    elif f["pause_frac"] > 0.15:
        bits.append("frequent pauses/holds")
    if f["amp_std"] > 15:
        bits.append("stroke length changes a lot")
    if f["trend"] > 0.25:
        bits.append("speeding up")
    elif f["trend"] < -0.25:
        bits.append("slowing down")
    return "; ".join(bits)


# ----------------------------------------------------------------- your acts
def act_name(s):
    """'Gag hold' / 'gag-hold' -> 'gag_hold'."""
    return re.sub(r"[^a-z0-9_]+", "", re.sub(r"[\s\-]+", "_", str(s or "").strip().lower())).strip("_")


def acts_path(cache):
    return os.path.join(cache, "acts.json")


def load_acts(cache):
    """Your act list: the built-in acts plus any you added, each with a description. Saved in acts.json."""
    data = {}
    try:
        with open(acts_path(cache), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        pass
    saved = data.get("acts", {}) if isinstance(data, dict) else {}
    acts = {}
    for name, desc in BUILTIN_ACTS.items():
        a = saved.get(name) or {}
        acts[name] = {"description": a.get("description", desc), "builtin": True}
    for name, a in saved.items():
        n = act_name(name)
        if n and n not in acts and isinstance(a, dict):
            acts[n] = {"description": str(a.get("description", "")), "builtin": False, "added": a.get("added", "")}
    acts["other"] = acts.pop("other")          # keep "other" last
    return acts, (data.get("settings", {}) if isinstance(data, dict) else {})


def save_acts(cache, acts, settings=None):
    os.makedirs(cache, exist_ok=True)
    old_settings = load_acts(cache)[1]
    out = {"version": 1, "settings": {**old_settings, **(settings or {})},
           "acts": {n: {k: v for k, v in a.items() if k != "builtin"} for n, a in acts.items()}}
    tmp = acts_path(cache) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    os.replace(tmp, acts_path(cache))


def add_acts(cache, names, source):
    """Add new act names (from --labels or your label files) to the saved list. Returns the ones that were new."""
    acts, _ = load_acts(cache)
    new = []
    for n in names:
        n = act_name(n)
        if n and n not in acts and n not in IGNORE_DEFAULT:
            acts[n] = {"description": "", "builtin": False, "added": time.strftime("%Y-%m-%d"), "from": source}
            new.append(n)
    if new:
        acts["other"] = acts.pop("other")
        save_acts(cache, acts)
    return new


def saved_analyses(cache):
    out = []
    for path in sorted(glob.glob(os.path.join(glob.escape(cache), "*.analysis.json"))):
        try:
            with open(path, encoding="utf-8") as f:
                out.append(json.load(f))
        except (OSError, ValueError):
            continue
    return out


def act_profile(cache):
    """What your training says about each act: how much there is, how it's spread, how your own labelled
    examples move, and how often the vision model disagreed with your labels."""
    prof = {}
    for a in saved_analyses(cache):
        src = a.get("source_id", "")
        run = None
        for w in a.get("windows", []):
            act, f = w.get("act"), w.get("features")
            if not act or act in IGNORE_DEFAULT or not f:
                run = None
                continue
            p = prof.setdefault(act, {"seconds": 0.0, "videos": set(), "segments": [], "feats": [], "manual": [],
                                      "manual_n": 0, "disagree": 0})
            dur = w["end"] - w["start"]
            p["seconds"] += dur
            p["videos"].add(src)
            if run and run[0] == act and abs(run[1] - w["start"]) < 0.05:
                p["segments"][-1] += dur
            else:
                p["segments"].append(dur)
            run = (act, w["end"])
            p["feats"].append((f, dur))
            if w.get("source") == "manual":
                p["manual"].append((f, dur))
                if w.get("vlm") and w["vlm"].get("act") and not provisional(w):
                    p["manual_n"] += 1
                    p["disagree"] += w["vlm"]["act"] != act
    return prof


def mean_features(items):
    tw = sum(d for _, d in items) or 1.0
    keys = ("rate", "amp", "amp_std", "center", "top", "bottom", "irregularity", "asym", "velocity", "pause_frac")
    m = {k: sum(f.get(k, 0) * d for f, d in items) / tw for k in keys}
    m.update(trend=0, seconds=tw)
    return m


def learned_hints(cache):
    """'how your labelled examples of each act move', for acts you have labelled at least twice."""
    hints = {}
    for act, p in act_profile(cache).items():
        if len(p["manual"]) >= 2:
            # Never learn duration priors from unchecked model predictions. Besides biasing
            # the next answer, that would change the cache key each time a run resumes.
            hints[act] = describe(mean_features(p["manual"]))
    return hints


def act_health(cache, acts):
    """Acts that need more description: limited examples, scattered examples, or often mislabelled."""
    flags = {}
    prof = act_profile(cache)
    for name, a in acts.items():
        if name in IGNORE_DEFAULT:
            continue
        p = prof.get(name)
        why = []
        if not a["builtin"] and not a["description"].strip():
            why.append("it has no description yet")
        if p:
            if p["seconds"] < 120 or len(p["videos"]) < 2:
                why.append(f"limited examples ({p['seconds']:.0f} s from {len(p['videos'])} video(s))")
            segs = sorted(p["segments"])
            rates = [f["rate"] for f, _ in p["feats"]]
            spread = (st.pstdev(rates) / max(0.05, st.mean(rates))) if len(rates) > 2 else 0
            centers = [f["center"] for f, _ in p["feats"]]
            if len(segs) >= 4 and segs[len(segs) // 2] < 6:
                why.append(f"scattered into many short pieces ({len(segs)} pieces, mostly under 6 s)")
            elif spread > 0.6 or (len(centers) > 2 and st.pstdev(centers) > 22):
                why.append("its examples move very differently from each other")
            if p["manual_n"] >= 3 and p["disagree"] / p["manual_n"] >= 0.3:
                why.append(f"the vision model often labels it wrong ({p['disagree']} of {p['manual_n']} of your labels)")
        elif not a["builtin"]:
            why.append("no examples yet")
        if why:
            flags[name] = why
    return flags


# ----------------------------------------------------------------- stop & save
class StopRequested(Exception):
    pass


class StopKey:
    """Press S (or Esc) while the trainer analyses to stop at once; progress is saved."""

    def __init__(self):
        self.requested, self._tty, self._win = False, None, None
        self.cancelled = None

    def __enter__(self):
        self.requested = False
        try:
            if sys.stdin and sys.stdin.isatty():
                if os.name == "nt":
                    import msvcrt
                    self._win = msvcrt
                else:
                    import termios
                    import tty
                    fd = sys.stdin.fileno()
                    self._tty = (fd, termios.tcgetattr(fd))
                    tty.setcbreak(fd)
        except Exception:  # noqa: BLE001 - no keyboard: Ctrl+C still works
            self._tty = self._win = None
        return self

    def __exit__(self, *exc):
        if self._tty:
            import termios
            termios.tcsetattr(self._tty[0], termios.TCSADRAIN, self._tty[1])
            self._tty = None
        self._win = None

    def check(self):
        try:
            if self._win:
                while self._win.kbhit():
                    if self._win.getwch().lower() in ("s", "\x1b"):
                        self.requested = True
            elif self._tty:
                import select
                while select.select([self._tty[0]], [], [], 0)[0]:
                    if os.read(self._tty[0], 1).decode("utf-8", "ignore").lower() in ("s", "\x1b"):
                        self.requested = True
        except Exception:  # noqa: BLE001
            pass
        return self.requested or bool(self.cancelled and self.cancelled())


STOP = StopKey()


def stoppable(fn, *a, during=None, **k):
    """Run a slow call (a vision-model request) so that pressing S stops at once instead of waiting for it."""
    out = {}

    def target():
        try:
            out["v"] = fn(*a, **k)
        except BaseException as e:  # noqa: BLE001
            out["e"] = e
    th = threading.Thread(target=target, daemon=True)
    th.start()
    if during is not None:
        # Run native CPU inference on the calling thread. Only the HTTP wait is interruptible.
        during()
        if STOP.check():
            raise StopRequested()
    while th.is_alive():
        th.join(0.15)
        if STOP.check():
            raise StopRequested()
    if "e" in out:
        raise out["e"]
    return out.get("v")


# ----------------------------------------------------------------- video + VLM
def ffmpeg_path():
    return os.environ.get("HANDY_FFMPEG") or "ffmpeg"


def grab_frame(video, t_sec, width):
    # -nostdin + no stdin: ffmpeg must not read the keyboard, or it swallows the S (stop) key and resets the terminal
    cmd = [ffmpeg_path(), "-nostdin", "-loglevel", "error", "-ss", f"{t_sec:.2f}", "-i", video,
           "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "5",
           "-f", "image2pipe", "-vcodec", "mjpeg", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        return r.stdout if r.returncode == 0 and r.stdout else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def grab_many(video, times, width):
    """Read a short ordered burst with one FFmpeg seek. Preserve the old per-frame fallback."""
    stamps = [float(f"{x:.2f}") for x in times]  # same centisecond precision as grab_frame
    if (2 <= len(times) <= 8 and stamps[-1] - stamps[0] <= 12
            and all(a < b for a, b in zip(stamps, stamps[1:]))):
        # FFmpeg rebases PTS after a seek. Round each endpoint in stream ticks
        # before subtracting to avoid shifting boundary samples by a frame.
        # If targets collide or the stream lacks timestamps, fall back below.
        ticks = [f"(round({stamp:.2f}/TB)-round({stamps[0]:.2f}/TB))" for stamp in stamps]
        expr = "+".join(f"gte(pts,{x})*if(isnan(prev_pts),1,lt(prev_pts,{x}))" for x in ticks)
        cmd = [ffmpeg_path(), "-nostdin", "-loglevel", "error", "-ss", f"{stamps[0]:.2f}",
               "-t", f"{stamps[-1]-stamps[0]+1:.2f}", "-i", video, "-frames:v", str(len(times)),
               "-vf", f"select='{expr}',scale={width}:-2", "-vsync", "0", "-q:v", "5",
               "-f", "image2pipe", "-vcodec", "mjpeg", "-"]
        try:
            res = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
            pieces = res.stdout.split(b"\xff\xd9")
            if (res.returncode == 0 and len(pieces) == len(times)+1 and not pieces[-1]
                    and all(p.startswith(b"\xff\xd8") for p in pieces[:-1])):
                return [p+b"\xff\xd9" for p in pieces[:-1]]
        except (OSError, subprocess.TimeoutExpired):
            pass
    return [grab_frame(video, t, width) for t in times]


def stage(args, message):
    if getattr(args, "progress", None):
        args.progress.stage(message)


def act_menu(acts, hints):
    """The act list as the vision model sees it: each label with its meaning, plus how the user's own
    labelled examples of it move on the toy."""
    lines = []
    for name, a in acts.items():
        line = f"- {name}: {a['description'].strip() or name.replace('_', ' ')}"
        if hints.get(name):
            line += f" (in the user's own labelled examples the toy moves: {hints[name]})"
        lines.append(line)
    return "\n".join(lines)


# A contact describes the mechanism driving the script. Visible anatomy alone is insufficient.
CONTACTS = {
    "blowjob": "mouth", "deepthroat": "mouth", "handjob": "hand", "oral_manual": "both",
    "titjob": "between_breasts", "footjob": "feet", "teasing": "light",
    **dict.fromkeys(("cowgirl", "reverse_cowgirl", "missionary", "doggy", "standing",
                     "spooning", "prone", "seated", "intercourse"), "pelvic"),
}
CONTACT_SET = set(CONTACTS.values()) | {"other", "unclear"}
VISION_REVISION = 2


def frame_prompt(n):
    return (
        f"Inspect the {n} images in order. Classify the primary active contact in EACH image. "
        "Ignore exposed body parts in the background, camera framing and text overlays. "
        "Tokens: hand, mouth, both (simultaneous active hand and mouth), feet, pelvic (intercourse), "
        "between_breasts (shaft visibly held between BOTH breasts and moved by them, never just breasts "
        "in view or a hand in front of the chest), light (non-rhythmic teasing), other (clearly different "
        "or inactive), unclear (hidden, cutaway or uncertain). "
        f"Return contacts as exactly {n} strings, one per image. "
    )


def visual_request(args, prompt, frames):
    content = [{"type": "text", "text": prompt}] + [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(fr).decode()}}
        for fr in frames
    ]
    system = "Classify adult video frames for motion analysis. Use only visible evidence. Output one JSON object."
    return chat(args, system, content)


def vlm_query(args, frames, start, end, feat, labels):
    acts = getattr(args, "acts", None) or {n: {"description": BUILTIN_ACTS.get(n, "")} for n in labels}
    prompt = (
        f"Ordered frames from {start:g}s to {end:g}s. " + frame_prompt(len(frames)) +
        "Then choose the act driving the motion. Set changed=true only for a switch to another activity. "
        "Normal movement, a change in depth, a different camera angle or an obscured frame is not a switch. "
        "Use unknown for insufficient evidence, other for a clear non-match. "
        "Prefer a specific position only if relative posture and facing direction are visible. "
        "Side-lying, prone, seated and standing take precedence over general front/rear positions. "
        "If only intercourse is clear, use intercourse. Follow the definitions of custom labels.\n"
        f"{act_menu(acts, getattr(args, 'hints', None) or {})}\n"
        f"Script context for correspondence only: {describe(feat)}. Speed and depth cannot establish contact. "
        'JSON keys in order: {"contacts": [...], "changed": false, "position": "short posture", '
        '"act": "one exact label", "confidence": 0.0, "who_moves": "short", '
        '"movement": "brief visual evidence", "correspondence": "brief timing match"}. '
        "Give confidence between 0 and 1."
    )
    if getattr(args, "retry_unknown", False):
        prompt = frame_prompt(len(frames)) + act_menu(acts, {}) + "\n" + (
            "Choose the main act, unknown if unclear. Use changed=true only for a switch to a different activity. "
            "Judge only these images. A change in camera, speed, depth or phase of the same action is not "
            "a switch. For contacts use only these exact strings: " + ", ".join(sorted(CONTACT_SET)) +
            '. Use a JSON boolean for changed and a number from 0 to 1 for confidence. '
            'Return just {"contacts": [...], "changed": false, "act": "exact label", "confidence": 0.0}.')
    return parse_vlm(visual_request(args, prompt, frames), labels, len(frames))


def verify_contact(args, frames):
    # No label list, first answer, personal hints or script features in this request.
    prompt = frame_prompt(len(frames)) + 'Reply with only {"contacts": [...]}.'
    return read_contacts(json_answer(visual_request(args, prompt, frames)), len(frames))


class VLMError(Exception):
    def __init__(self, status, message):
        super().__init__(f"HTTP {status}: {message}" if status else message)
        self.status, self.message = status, message


def chat(args, system, content, max_tokens=500):
    """POST one chat request. Raises VLMError carrying the server's own error text."""
    if getattr(args, "no_system", False):          # some chat templates reject a system message
        messages = [{"role": "user", "content": [{"type": "text", "text": system}] + content}]
    else:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": content}]
    body = {"model": args.model, "messages": messages, "temperature": 0.0, "max_tokens": max_tokens}
    req = urllib.request.Request(
        args.vlm_url.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {args.api_key}"} if args.api_key else {})})
    for attempt in range(3):
        try:
            with getattr(args, "urlopen", urllib.request.urlopen)(req, timeout=args.timeout) as r:
                return json.load(r)["choices"][0]["message"]["content"] or ""
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            try:
                j = json.loads(raw)
                err = j.get("error")
                msg = err.get("message") if isinstance(err, dict) else (err or j.get("message") or raw)
            except ValueError:
                msg = raw
            msg = str(msg).strip()[:500] or e.reason
            if 400 <= e.code < 500 or attempt == 2:       # a bad request won't fix itself by retrying
                raise VLMError(e.code, msg) from None
        except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError) as e:
            if attempt == 2:
                raise VLMError(0, str(getattr(e, "reason", e))) from None
        time.sleep(2 * (attempt + 1))


def explain(err):
    """Plain-language diagnosis of a model server error."""
    m = (err.message if isinstance(err, VLMError) else str(err)).lower()
    if any(k in m for k in ("image", "vision", "multimodal", "mmproj", "multi-modal", "clip")):
        return ("The loaded model can't read images. In LM Studio, load a model with the yellow eye /\n"
                "    'Vision' badge (e.g. a Qwen3-VL or Gemma vision build). Some downloads need the\n"
                "    separate mmproj (vision) file too: on the model's download page, get the variant\n"
                "    marked Vision, or download the mmproj file next to the model.")
    if any(k in m for k in ("context", "n_ctx", "too long", "exceed", "tokens to keep", "overflow")):
        return ("The request is bigger than the model's context length. In LM Studio's Developer tab,\n"
                "    open the loaded model's settings, set Context Length to 8192 (or 16384), and reload it.")
    if any(k in m for k in ("template", "jinja", "role", "system")):
        return "The model's chat template rejected the message format (the trainer adjusts for this automatically)."
    if any(k in m for k in ("not found", "no model", "not loaded", "model")):
        return ("The model name doesn't match a loaded model. Load the model in LM Studio and pick it\n"
                "    from the list (guided mode), or copy its exact API identifier for --model.")
    if isinstance(err, VLMError) and err.status == 0:
        return "Can't reach the model server. Is LM Studio's server Status set to Running?"
    return "See the server message above. LM Studio's Developer tab log shows more detail."


TEST_JPEG = base64.b64decode(  # 64x64 grey JPEG, so the self-test needs no ffmpeg
    "/9j/4AAQSkZJRgABAgAAAQABAAD//gAQTGF2YzYwLjMxLjEwMgD/2wBDAAgKCgsKCw0NDQ0NDRAPEBAQEBAQEBAQEBASEhIVFRUS"
    "EhIQEBISFBQVFRcXFxUVFRUXFxkZGR4eHBwjIyQrKzP/xABKAAEAAAAAAAAAAAAAAAAAAAAAAQEAAAAAAAAAAAAAAAAAAAAAEAEA"
    "AAAAAAAAAAAAAAAAAAAAEQEAAAAAAAAAAAAAAAAAAAAA/8AAEQgAQABAAwEiAAIRAAMRAP/aAAwDAQACEQMRAD8AAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAA/9k=")


def self_test(args):
    """One small request to check the server + model accept images. Returns None if OK, else the error."""
    content = [{"type": "text", "text": 'This is a connection test. Reply with exactly: {"ok": true}'},
               {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(TEST_JPEG).decode()}}]
    for _ in range(2):
        try:
            chat(args, "You are a helpful assistant.", content, max_tokens=20)
            return None
        except VLMError as e:
            m = e.message.lower()
            if not getattr(args, "no_system", False) and any(k in m for k in ("template", "jinja", "role", "system")):
                args.no_system = True
                continue
            return e
    return None


def report(err):
    print(f"\n! The model server returned an error:\n    {err}", file=sys.stderr)
    print(f"  What it means:\n    {explain(err)}\n", file=sys.stderr)


def norm_label(s, labels):
    token = re.sub(r"[\s\-]+", "_", s.strip().lower()) if isinstance(s, str) else ""
    if token not in labels:
        token = {"deep_throat": "deepthroat", "reverse_cow_girl": "reverse_cowgirl",
                 "cow_girl": "cowgirl", "doggy_style": "doggy", "doggystyle": "doggy"}.get(token, token)
    return token if token in labels else "unknown"


def json_answer(text):
    # Reject partial JSON, ambiguous alternatives and repeated keys, even in code fences.
    def unique(items):
        d = dict(items)
        if len(d) != len(items):
            raise ValueError("duplicate keys")
        return d
    if not isinstance(text, str):
        return {}
    text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text, flags=re.I)
    try:
        d = json.loads(text, object_pairs_hook=unique)
        return d if isinstance(d, dict) else {}
    except (ValueError, RecursionError):
        return {}


def read_contacts(d, n):
    seq = d.get("contacts")
    if not isinstance(seq, list) or len(seq) != n or not all(isinstance(c, str) and c in CONTACT_SET for c in seq):
        return []
    return seq


def abstain(vlm, reason, invalid=False):
    # Keep the candidate for review, never feed disputed notes into the library.
    return {**vlm, "candidate": vlm.get("act", "unknown"), "candidate_confidence": vlm.get("confidence"), "act": "unknown", "confidence": 0.0,
            "reason": reason, "invalid": invalid, "notes": "", "position": ""}


def supports(seq, contact):
    return (seq.count(contact) >= max(2, len(seq) // 2 + 1)
            and all(c in (contact, "unclear") for c in seq))


def parse_vlm(text, labels, n_frames=None):
    d = json_answer(text)
    act = norm_label(d.get("act"), labels)
    conf = d.get("confidence")
    vlm = {"act": act, "position": "", "notes": "", "who_moves": ""}
    if act == "unknown" and str(d.get("act")).strip().lower() != "unknown":
        return abstain(vlm, "invalid JSON or label", True)
    if type(conf) not in (int, float) or not 0 <= conf <= 1:
        return abstain(vlm, "invalid confidence", True)
    vlm["confidence"] = conf
    seq = read_contacts(d, n_frames)
    vlm["contacts"] = seq
    if not seq or type(d.get("changed")) is not bool:
        return abstain(vlm, "missing or invalid frame evidence", True)
    if d["changed"]:
        return abstain(vlm, "action changes within window")
    if act == "unknown" or all(c == "unclear" for c in seq):
        return abstain(vlm, "contact obscured")
    if act != "other":
        expected = CONTACTS.get(act)
        if not expected:  # user-defined acts may use 'other' for a contact outside the menu
            expected = next((c for c in seq if c != "unclear"), None)
        if not supports(seq, expected):
            return abstain(vlm, "insufficient or conflicting frame evidence")
    for k in ("position", "who_moves"):
        if isinstance(d.get(k), str):
            vlm[k] = d[k][:80]
    vlm["notes"] = " ".join(d[k] for k in ("movement", "correspondence") if isinstance(d.get(k), str))[:600]
    return vlm


# ----------------------------------------------------------------- labels csv
def parse_time(s):
    s = str(s).strip()
    if ":" in s:
        sec = 0.0
        for part in s.split(":"):
            sec = sec * 60 + float(part)
        return sec
    return float(s)


def fmt_time(sec):
    m, s = divmod(sec, 60)
    return f"{int(m)}:{s:05.2f}"


def load_labels_csv(path, labels):
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            try:
                rows.append({
                    "start": parse_time(r["start"]), "end": parse_time(r["end"]),
                    # your labels are authoritative: new act names are allowed
                    "act": re.sub(r"[\s\-]+", "_", str(r.get("act") or "").strip().lower()) or "other",
                    "notes": (r.get("notes") or "").strip(),
                    "position": (r.get("position") or "").strip(),
                })
            except (KeyError, ValueError):
                continue
    return rows


def best_row(rows, s, e):
    best, ov = None, 0.0
    for r in rows:
        o = min(e, r["end"]) - max(s, r["start"])
        if o > ov:
            best, ov = r, o
    return best if ov >= (e - s) * 0.4 else None


# ----------------------------------------------------------------- analyze
def find_script(video):
    stem = os.path.splitext(video)[0]
    for cand in (stem + ".funscript", stem + ".Funscript"):
        if os.path.exists(cand):
            return cand
    hits = glob.glob(glob.escape(stem) + "*.funscript")
    return hits[0] if hits else None


def load_specialist(args):
    if not getattr(args, "hybrid", False):
        return
    if not args.vlm_url:
        sys.exit("Hybrid mode requires your vision server as well as the local classifier.")
    print(f"Loading local frame classifier on {args.device}...", flush=True)
    try:
        from specialist import Classifier
        args.specialist = Classifier(args.device)
        if getattr(args, "fast", False):
            args.specialist.mirror = False
            args.specialist.version += "-single"
    except Exception as exc:
        sys.exit(f"Hybrid mode could not start. {exc}\nOpen Advanced in Start Trainer and choose Repair, or use standard mode.")


def motion_points(ext, s, e):
    """Clip strictly to the current slice, preserving interpolated positions across long holds."""
    if not ext:
        return []
    a, b = s * 1000, e * 1000
    return ([(a, pos_at(ext, a))] + [(t, p) for t, p in ext if a < t < b] + [(b, pos_at(ext, b))])


def refine(args, video, s, e, frames, width, vlm, scores):
    import hybrid
    primary = vlm["act"]
    summary = hybrid.summarize(scores)
    trace = {"version": args.specialist.version, "primary": primary,
             "primary_confidence": vlm["confidence"], **summary}
    vlm["hybrid"] = trace
    act, why = hybrid.decide(primary, summary)
    if act is None:
        oral = primary in hybrid.ORAL
        n = len(frames)
        depth = None
        if oral:
            depth = hybrid.depth_samples(args.motion_points, s, e, n)
            trace["depth"] = depth
            times = depth["times"]
            if getattr(args, "retry_unknown", False) and times:
                # Preserve event spacing, move the sample slightly away from peak occlusion.
                shift = .08 if times[-1] + .08 < e else (-.08 if times[0] - .08 > s else 0)
                times = [round(t + shift, 3) for t in times]
        else:
            times = [round(s + (e - s) * (i + (.25 if i % 2 == 0 else .75)) / n, 3) for i in range(n)]
        stage(args, "Reading verification frames")
        focused = grab_many(video, times, width)
        if len(focused) < 2 or not all(focused):
            return abstain(vlm, "focused sample unavailable", True)
        trace["times"] = times
        prompt = hybrid.prompt(oral, len(focused))
        stage(args, "LM Studio verification")
        d = json_answer(stoppable(visual_request, args, prompt, focused))
        obs = d.get("observations")
        valid = ({"near_base", "partial"} if oral else set(hybrid.POSES)) | {"other", "hidden"}
        if (not isinstance(obs, list) or len(obs) != len(focused) or type(d.get("changed")) is not bool
                or any(not isinstance(x, str) or x not in valid for x in obs)):
            return abstain(vlm, "invalid focused observations", True)
        trace["observations"] = obs
        if d["changed"]:
            return preserve_contact(abstain(vlm, "focused view shows an action change"))
        act, why = hybrid.decide(primary, summary, obs, depth)
    if act == "unknown" and why:
        return preserve_contact(abstain(vlm, why))
    if act != primary:
        # A corrected label must never export a description of a different action.
        vlm.update(act=act, notes="", position="", who_moves="", confidence=min(vlm["confidence"], .75))
    if why:
        trace["review"] = why
    return vlm


def preserve_contact(answer):
    """Depth uncertainty can leave the contact clear. Never infer a specific depth here."""
    if not answer or answer.get("act") != "unknown" or answer.get("invalid"):
        return answer
    trace = answer.get("hybrid") or {}
    obs = trace.get("observations") or []
    contacts = answer.get("contacts") or []
    if (trace.get("primary") not in {"blowjob", "deepthroat"} or
            trace.get("primary_confidence", 0) < .7 or len(contacts) < 3 or
            not supports(contacts, "mouth") or
            len(obs) < 2 or not set(obs) <= {"partial", "near_base", "hidden"}):
        return answer
    visible = obs.count("partial") + obs.count("near_base")
    mixed = "partial" in obs and "near_base" in obs
    # A reported change is explainable only when we actually see both depths.
    if answer.get("reason") not in {"isolated or mixed depth evidence, split or check this interval",
                                    "oral depth obscured or disagrees with initial label",
                                    "focused view shows an action change"}:
        return answer
    if answer.get("reason") == "focused view shows an action change" and not mixed:
        return answer
    if trace.get("winner") != "bj":
        if trace.get("winner") or visible < 2 or set(contacts) != {"mouth"} or not mixed:
            return answer
    if not mixed and visible:
        return answer
    trace = {**trace, "review": "Oral contact supported • depth unresolved",
             "depth_reason": answer.get("reason")}
    return {**answer, "act": "oral_unspecified", "confidence": .6, "hybrid": trace,
            "reason": "", "notes": "", "position": "", "who_moves": ""}


def provisional(w):
    """A prior review may have moved a boundary while keeping a different interval's prediction."""
    answer = w.get("vlm") or {}
    if "vision_key" in answer and answer["vision_key"] is None:
        return True
    return any(t < w["start"]-.01 or t > w["end"]+.01
               for t in (answer.get("hybrid") or {}).get("times", []))


def broad_suggestion(w):
    """Review only. Do not silently turn a subtype conflict into an accepted library label."""
    if w.get("source") != "vlm" or w.get("act") != "unknown" or provisional(w):
        return None
    a = w.get("vlm") or {}
    if a.get("invalid") or not a.get("vision_key") or a.get("act") != "unknown":
        return None
    h = a.get("hybrid") or {}
    c, obs = a.get("contacts") or [], h.get("observations") or []
    why, label, winner = a.get("reason", ""), a.get("candidate"), h.get("winner")
    if len(c) != 4:
        return None
    if label in {"blowjob", "deepthroat", "oral_manual"} and winner == "bj":
        if (why == "visual depth lacks repeated low points or a sustained low hold"
                and c == ["mouth"] * 4 and obs.count("near_base") >= 2
                and set(obs) <= {"hidden", "near_base"}):
            return dict(label="oral_unspecified", kind="depth", detail="Contact agrees. Depth is unconfirmed.")
        if (why == "insufficient or conflicting frame evidence" and set(c) <= {"hand", "mouth", "both"}
                and c.count("mouth")+c.count("both") >= 3):
            return dict(label="oral_unspecified", kind="mixed", detail="Mixed contact. Check the video first.")
    if (label == "intercourse" and winner in {"missionary", "cowgirl", "doggy", "side", "standing"}
            and why.startswith("specialist suggests ") and "posture suggests" in why
            and c == ["pelvic"]*4 and len(obs) == 4 and len(set(obs)) == 1
            and obs[0] in {"astride_toward", "astride_away", "rear_supported", "face_down",
                           "side_by_side", "upright_seated", "both_standing", "front_supine"}):
        return dict(label="intercourse", kind="pose", detail="Contact agrees. Position is disputed.")
    return None


# Optional evidence layer. Keep the first decision intact for replay and comparison.
CONSENSUS_VERSION = 1


def unanimous_family(trace):
    if not isinstance(trace, dict) or not isinstance(trace.get("scores"), dict):
        return False
    winner = trace.get("winner")
    if not isinstance(winner, str):
        return False
    score = trace["scores"].get(winner)
    return (winner and trace.get("votes") == [winner]*4 and
            type(score) in (int, float) and .90 <= score <= 1)


def second_times(w):
    s, e = w["start"], w["end"]
    return [round(s + (e-s)*f, 2) for f in (.0625, .4375, .5625, .9375)]


def consensus_route(w):
    """Return (destination, reason, needs_blind_read) or None. No confidence-only overrides."""
    a = w.get("vlm")
    if (w.get("source") != "vlm" or w.get("act") != "unknown" or not isinstance(a, dict)
            or a.get("act") != "unknown" or a.get("invalid") is not False or not a.get("vision_key")
            or a.get("frame_count") != 4 or not isinstance(a.get("reason"), str)
            or not isinstance(a.get("candidate"), str) or w["end"] - w["start"] < .6):
        return None
    h = a.get("hybrid")
    contacts = read_contacts(a, 4)
    if not contacts or not unanimous_family(h):
        return None
    stamps, obs = h.get("times", []), h.get("observations", [])
    if (not isinstance(stamps, list) or not isinstance(obs, list)
            or any(type(t) not in (int, float) or not math.isfinite(t) for t in stamps)
            or any(not isinstance(x, str) for x in obs) or provisional(w)):
        return None
    broad = broad_suggestion(w)
    if broad and broad["kind"] in ("pose", "depth"):
        # The existing focused read has already verified the parent, not the subtype.
        if (h.get("primary") == a["candidate"] and len(obs) == 4 and len(stamps) == 4
                and len(set(stamps)) == 4 and all(w["start"] <= t <= w["end"] for t in stamps)):
            return broad["label"], broad["kind"], False
    if (a.get("reason") != "insufficient or conflicting frame evidence"
            or a["candidate"] not in CONTACTS):
        return None
    winner = h["winner"]
    if (winner == "bj" and a["candidate"] in ("blowjob", "deepthroat", "oral_manual")
            and set(contacts) <= {"mouth", "both", "hand"}
            and sum(x in ("mouth", "both") for x in contacts) == 2):
        # A split read can request confirmation, never establish depth by itself.
        return "oral_unspecified", "mixed", True
    if broad and broad["kind"] == "mixed":
        return "oral_unspecified", "mixed", True
    if winner in ("handjob", "footjob") and contacts == [CONTACTS[winner]]*4:
        return winner, "unanimous", True
    return None


def check_consensus(args, video, w):
    """One additional blind pass on shifted frames. Never replace the original model decision."""
    if not getattr(args, "consensus", False) or not getattr(args, "specialist", None):
        return False
    route = consensus_route(w)
    if not route or not route[2]:
        return False
    import hybrid
    a = w["vlm"]
    times = second_times(w)
    prior = a.get("second_read") or {}
    if (isinstance(prior, dict) and prior.get("version") == CONSENSUS_VERSION and prior.get("times") == times
            and prior.get("key") == a["vision_key"]):
        return False
    progress = getattr(args, "progress", None)
    if hasattr(progress, "verify"):
        progress.verify()
    stage(args, "Checking conflicting evidence on new frames")
    frames = grab_many(video, times, a.get("width") or args.width)
    if STOP.check():
        raise StopRequested()
    if len(frames) != 4 or not all(frames):
        return False
    summary = hybrid.summarize(args.specialist.score(frames))
    if STOP.check():
        raise StopRequested()
    record = dict(version=CONSENSUS_VERSION, key=a["vision_key"], times=times, specialist=summary)
    if unanimous_family(summary) and summary["winner"] == a["hybrid"]["winner"]:
        prompt = frame_prompt(4) + (
            "Use unclear when contact cannot be seen. Set changed=true for an activity switch. "
            'Return only {"contacts":[four tokens in order],"changed":false}.')
        try:
            result = json_answer(stoppable(visual_request, args, prompt, frames))
        except VLMError:
            print("  ! Optional verification unavailable. Kept original decision.")
            return False
        contacts = read_contacts(result, 4)
        if not contacts or type(result.get("changed")) is not bool:
            return False
        record.update(contacts=contacts, changed=result["changed"])
    a["second_read"] = record
    return True


def consensus_decision(w):
    """Checked rows, accepted labels, stale and malformed evidence never enter this path."""
    route = consensus_route(w)
    if not route:
        return None
    label, reason, fresh = route
    if fresh:
        a = w["vlm"]
        second = a.get("second_read") or {}
        if not isinstance(second, dict):
            return None
        summary = second.get("specialist") or {}
        contacts = read_contacts(second, 4)
        if (second.get("version") != CONSENSUS_VERSION or second.get("key") != a["vision_key"]
                or second.get("times") != second_times(w)
                or second.get("changed") is not False or len(contacts) != 4
                or not unanimous_family(summary) or summary["winner"] != a["hybrid"]["winner"]):
            return None
        if reason == "mixed":
            if not set(contacts) <= {"mouth", "both"}:
                return None
        elif contacts != [CONTACTS[label]]*4:
            return None
    return label, reason


def consensus_segments(windows, ignore, stats, threshold):
    """Isolate additions so an adjacent recovery cannot change a previously rated phrase."""
    extra = []
    for w in windows:
        decision = consensus_decision(w)
        if not decision or decision[0] in ignore or threshold > .6:
            continue
        label, reason = decision
        stats[reason] = stats.get(reason, 0) + 1
        extra.append(dict(w, act=label, confidence=.6, notes="", position="", consensus=True))
    return merge_windows(extra, ignore)


def evidence_text(w):
    if provisional(w):
        return "" if w.get("source") == "manual" else "Earlier prediction used different timing. Retry this interval."
    if w.get("source") != "manual" and (w.get("vlm") or {}).get("personal_route"):
        return "Visual memory and frame classifier agreed"
    trace = (w.get("vlm") or {}).get("hybrid")
    if not trace or w.get("source") == "manual":
        return ""
    answer = w["vlm"]
    parts = ["First pass " + (answer.get("candidate") or trace["primary"]),
             "specialist " + (trace["winner"] or "uncertain")]
    if trace.get("first_contacts"):
        parts.append("Original contacts " + ", ".join(trace["first_contacts"]))
    if answer.get("contacts"):
        parts.append("contacts " + ", ".join(answer["contacts"]))
    depth = trace.get("depth")
    if depth:
        parts.append(f"{depth['excursions']} low excursion(s)" + (" + low hold" if depth["hold"] else ""))
    if trace.get("observations"):
        parts.append("focused frames " + ", ".join(trace["observations"]))
    extra = consensus_decision(w)
    if extra:
        parts.append(f"Optional consensus export: {extra[0]} ({extra[1]})")
    return " | ".join(parts)


def query_window(args, video, s, e, feat, labels):
    """Ask the model about one window. If the server rejects the request as too big,
    step down to fewer/smaller frames and remember what works for later windows."""
    ladder = [(args.frames, args.width), (min(args.frames, 3), min(args.width, 512)), (2, min(args.width, 448))]
    ladder = [x for i, x in enumerate(ladder) if x not in ladder[:i]]
    level = getattr(args, "vlm_level", 0)
    while level < len(ladder):
        n, width = ladder[level]
        # Retry away from both the original midpoints and verification offsets.
        retry = getattr(args, "retry_unknown", False)
        times = [s + (e - s) * (i + ((.75 if i % 2 == 0 else .25) if retry else .5)) / n
                 for i in range(n)]
        stage(args, "Reading frames")
        frames = [fr for fr in grab_many(video, times, width) if fr]
        if STOP.check():
            raise StopRequested()
        if len(frames) < 2:
            print(f"  ! could not read frames at {fmt_time(s)} (is ffmpeg installed? is the video readable?)")
            return None
        print(f"  {fmt_time(s)}-{fmt_time(e)}  asking VLM ({len(frames)} frame{'s' if len(frames) > 1 else ''})...",
              end="", flush=True)
        try:
            specialist = getattr(args, "specialist", None)
            scores = None

            memory = getattr(args, "memory", None)
            use_shortcut = bool(memory and getattr(args, "shortcut", False) and not retry
                                and memory.report.get("eligible"))
            def classify():
                nonlocal scores
                scores = specialist.score(frames)
                if memory:
                    memory.store(args.visual_id, s, e, getattr(specialist, "descriptor", None))
                stage(args, "Waiting for LM Studio")

            # Overlap independent work when the local classifier leaves the GPU to the VLM.
            overlap = not use_shortcut and specialist is not None and getattr(args, "device", None) == "cpu"
            if overlap:
                stage(args, "CPU classifier and LM Studio")
            elif specialist is not None:
                stage(args, "Frame classifier")
                classify()
                if STOP.check():
                    raise StopRequested()
            else:
                stage(args, "Waiting for LM Studio")
            if use_shortcut:
                import hybrid
                result = memory.shortcut(specialist.descriptor, hybrid.summarize(scores))
                if result:
                    result.update(frame_count=len(frames), width=width)
                    print(f" {result['act']} (local visual match)")
                    return result
            vlm = stoppable(vlm_query, args, frames, s, e, feat, labels,
                            during=classify if overlap else None)
            vlm.update(frame_count=len(frames), width=width)
            if vlm["act"] == "titjob":
                if vlm["confidence"] < 0.80:
                    vlm = abstain(vlm, "below confirmation threshold")
                else:
                    # Sample different instants, avoiding the exact midpoints of pass one.
                    stage(args, "Reading verification frames")
                    verify_times = [s + (e - s) * (i + (0.25 if i % 2 == 0 else 0.75)) / n for i in range(n)]
                    extra = [fr for fr in grab_many(video, verify_times, width) if fr]
                    stage(args, "LM Studio verification")
                    check = stoppable(verify_contact, args, extra) if len(extra) >= 2 else []
                    vlm["verification"] = check
                    if not supports(check, "between_breasts"):
                        vlm = abstain(vlm, "second sample did not confirm contact")
            if scores is not None:
                vlm = refine(args, video, s, e, frames, width, vlm, scores)
            print(f" {vlm['act']}" + (f" ({vlm['reason']})" if vlm.get("reason") else ""))
            return vlm
        except VLMError as err:
            print(" failed")
            m = err.message.lower()
            too_big = err.status in (400, 413) and not any(
                k in m for k in ("image", "vision", "multimodal", "mmproj", "not found", "no model", "not loaded"))
            if too_big and level + 1 < len(ladder):
                level += 1
                args.vlm_level = level
                print(f"    server rejected it ({err.message[:120]}); retrying with "
                      f"{ladder[level][0]} smaller frame(s)")
                if not getattr(args, "ctx_tip", False):
                    args.ctx_tip = True
                    print("    Tip: for better accuracy, raise Context Length to 8192+ in LM Studio's model\n"
                          "    settings (Developer tab), reload the model, and run this again.")
                continue
            report(err)
            raise SystemExit(1)
    return None


def fingerprint(ext):
    """Identity of a training video: its script's motion, not its file name."""
    return hashlib.sha1(json.dumps([[int(a), round(p, 1)] for a, p in ext]).encode()).hexdigest()[:12]


def stored_fingerprint(a):
    """Fingerprint of a saved analysis (older files didn't store one: rebuild it from their strokes)."""
    if a.get("fingerprint"):
        return a["fingerprint"]
    pts, last = [], None
    for w in a.get("windows", []):
        for t, p in w.get("strokes", []):
            if last is None or t > last:
                pts.append((t, p)); last = t
    return fingerprint(pts)


def find_cache(args, stem, fp):
    """The saved analysis for this exact video, or a free file name for a new one. A different video that
    happens to have the same file name as an earlier one gets its own file, so nothing is overwritten."""
    names = sorted(glob.glob(os.path.join(glob.escape(args.cache), glob.escape(stem) + ".analysis.json"))
                   + glob.glob(os.path.join(glob.escape(args.cache), glob.escape(stem) + "~*.analysis.json")))
    for path in names:
        try:
            with open(path, encoding="utf-8") as f:
                if stored_fingerprint(json.load(f)) == fp:
                    return path, False
        except (OSError, ValueError):
            continue
    plain = os.path.join(args.cache, stem + ".analysis.json")
    return (plain if not os.path.exists(plain) else os.path.join(args.cache, f"{stem}~{fp[:6]}.analysis.json")), bool(names)


def newest(paths):
    found = [p for p in paths if p and os.path.exists(p)]
    return max(found, key=os.path.getmtime) if found else None


def stored_ext(a):
    """A saved analysis's script turning points (enough to re-slice it without the video or the script)."""
    pts, last = [], None
    for w in a.get("windows", []):
        for t, p in w.get("strokes", []):
            if last is None or t > last:
                pts.append((t, p)); last = t
    return pts


def relabel(a, rows):
    """Preserve actual sample boundaries. Stored turning points can start late or end early."""
    ext = stored_ext(a)
    edges = sorted({round(x, 2) for r in rows for x in (r["start"], r["end"])})
    out = []
    for ow in a.get("windows", []):
        start, end = ow["start"], ow["end"]
        cuts = [start] + [x for x in edges if start < x < end] + [end]
        for s, e in zip(cuts, cuts[1:]):
            row = best_row(rows, s, e)
            prev = ow.get("vlm")
            if prev and "notes" not in prev:
                prev = dict(prev, notes="")
            if len(cuts) == 2:
                if not row and ow.get("source") != "manual":
                    out.append(ow)
                    continue
                w = dict(ow)
                if row:
                    w.pop("retry_reason", None)
                    w.pop("retry_key", None)
                if not row and provisional(ow):
                    prev = None
            else:
                # Split only this interval. Never reuse its whole-window answer on a fragment.
                pts = [pt for pt in ow.get("strokes", [])
                       if (s == start or pt[0] >= round(s*1000)) and (e == end or pt[0] <= round(e*1000))]
                feat = window_features(ext, s*1000, e*1000) if len(ext) >= 2 else None
                w = dict(start=s, end=e, features=feat, strokes=pts)
                prev = None
                if not row and ow.get("act") == "idle":
                    out.append({**w, "act":"idle", "confidence":1.0, "notes":"", "source":"auto"})
                    continue
            out.append(label_window(w, prev, row))
    a["windows"] = out
    a["reviewed"] = time.strftime("%Y-%m-%d %H:%M")
    return a


def write_labels_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["start", "end", "act", "notes"])
        for r in rows:
            wr.writerow([fmt_time(r["start"]), fmt_time(r["end"]), r["act"], r.get("notes", "")])


def write_json(path, data, **kw):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, **kw)
    os.replace(tmp, path)          # never leaves a half-written file, even if stopped mid-save


def vision_key(args, video):
    # Include the actual media and requested settings, but never save keys or URLs.
    stat = os.stat(video)
    data = [VISION_REVISION, stat.st_size, stat.st_mtime_ns, args.model, args.vlm_url,
            args.width, args.frames, args.window, act_menu(args.acts, args.hints)]
    if getattr(args, "specialist", None):
        data.extend(["hybrid-v1", args.specialist.version])
    memory = getattr(args, "memory", None)
    if memory and getattr(args, "shortcut", False) and memory.report.get("eligible"):
        data.extend(["local-route-v1", memory.revision])
    return hashlib.sha256(json.dumps(data).encode()).hexdigest()[:20]


def retryable(w):
    return w.get("act") == "unknown" and w.get("source") in ("vlm", "none")


def backup_analysis(path, data):
    backup = path + ".before-retry"
    if not os.path.isfile(backup):
        write_json(backup, data, separators=(",", ":"))


def recover_saved(cache, sid):
    """Re-evaluate previously stored evidence locally, without reading the video or running a model."""
    path = analysis_files(cache).get(sid)
    if not path:
        raise ValueError("Choose a saved video first.")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    recovered = 0
    for w in data["windows"]:
        if not retryable(w) or provisional(w):
            continue
        answer = preserve_contact(w.get("vlm"))
        if answer and answer["act"] == "oral_unspecified" and answer is not w.get("vlm"):
            if not recovered:
                backup_analysis(path, data)
            label_window(w, dict(answer,saved_contact=True), None)
            recovered += 1
    if recovered:
        write_json(path, data, separators=(",", ":"))
        write_review(argparse.Namespace(cache=cache), sid, data["windows"])
    return recovered


def retry_agreement(w, answer):
    """Recover the parent only when two independent reads support oral contact."""
    if not answer or answer.get("act") != "unknown" or provisional(w):
        return answer
    first = w.get("vlm") or {}
    if first.get("retry_model") or not first.get("vision_key") or w.get("source") != "vlm" or w["act"] != "unknown":
        return answer
    for a in (first, answer):
        h = a.get("hybrid") or {}
        c = read_contacts(a, 4)
        if (a.get("act") != "unknown" or a.get("frame_count") != 4 or a.get("invalid") is not False
                or a.get("candidate") not in ("blowjob", "deepthroat", "oral_manual")
                or a.get("reason") != "insufficient or conflicting frame evidence"
                or h.get("winner") != "bj" or not unanimous_family(h)
                or not set(c) <= {"mouth", "hand", "both"} or c.count("mouth") + c.count("both") < 3):
            return answer
    if "hand" in answer["contacts"]:
        return answer
    trace = dict(answer["hybrid"], review="Two reads agree on oral contact. Depth unresolved.",
                 first_contacts=first["contacts"], first_candidate=first["candidate"])
    return dict(answer, act="oral_unspecified", confidence=.6, hybrid=trace, reason="",
                notes="", position="", who_moves="")


def retry_unknowns(args, sid):
    """Update only the selected file's unresolved intervals, preserving its exact saved boundaries."""
    path = analysis_files(args.cache).get(sid)
    if not path:
        raise ValueError("Choose a saved video first.")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    video, media_status = resolve_media(data, getattr(args, "training", None))
    if media_status != "ok":
        raise ValueError(MEDIA_ERRORS[media_status])
    windows = data["windows"]
    if getattr(args, "memory", None):
        import visual
        args.visual_id = data.get("visual_id") or visual.media_id(video)
        args.memory.for_video(data.get("fingerprint"), args.visual_id)
    args.window = data["window"]
    args.acts, _ = load_acts(args.cache)
    args.hints = learned_hints(args.cache)
    resume_key = vision_key(args, video)
    args.hints = {}
    args.retry_unknown = True
    key = "retry2-" + vision_key(args, video)
    pending = [w for w in windows if retryable(w) and w.get("retry_key") != key]
    resolved = 0
    if not pending:
        return 0, 0
    ext = stored_ext(data)
    if len(ext) < 2:
        raise ValueError("Missing saved script points. Use Recheck with the original script.")
    backup_analysis(path, data)
    import uuid
    batch = uuid.uuid4().hex
    data["last_retry"] = batch
    if not data.get("media_signature"):
        data["media_signature"] = media_signature(video)
    try:
        for i, w in enumerate(pending, 1):
            if STOP.check():
                raise StopRequested()
            s, e = w["start"], w["end"]
            args.progress.begin(i, len(pending), s, e, windows[-1]["end"])
            args.motion_points = motion_points(ext, s, e)
            answer = query_window(args, video, s, e, w.get("features"), list(args.acts))
            answer = retry_agreement(w, answer)
            if answer and not answer.get("invalid"):
                w["retry_key"] = key
                if answer["act"] not in IGNORE_DEFAULT and answer["confidence"] >= .6:
                    answer.update(vision_key=resume_key, retry_model=args.model)
                    label_window(w, answer, None)
                    w["recovered_batch"] = batch
                    resolved += 1
                else:
                    # Record a valid new unknown if the former evidence belongs to an old boundary.
                    if answer["act"] == "unknown" and provisional(w):
                        answer.update(vision_key=resume_key, retry_model=args.model)
                        label_window(w, answer, None)
                    w["retry_reason"] = answer.get("reason") or "no confirmed label"
            write_json(path, data, separators=(",", ":"))
            args.progress.complete(True)
    finally:
        write_review(args, sid, windows)
    return resolved, len(pending)


def analyze(args, video, script):
    os.makedirs(args.cache, exist_ok=True)
    if getattr(args, "labels", None):           # --labels: extra acts for this and later runs
        add_acts(args.cache, args.labels.split(","), "command line")
    args.acts, _ = load_acts(args.cache)
    args.hints = learned_hints(args.cache)
    labels = list(args.acts)
    stem = os.path.splitext(os.path.basename(video))[0]

    pts = load_funscript(script)
    if len(pts) < 4:
        print(f"  ! {script} has too few actions, skipping")
        return None
    ext = extrema(pts)
    fp = fingerprint(ext)
    cache_path, name_clash = find_cache(args, stem, fp)
    if getattr(args, "recheck", False) and not os.path.exists(cache_path):
        prior = trained_index(args.cache).get(fp)
        if prior:
            cache_path, name_clash = prior[0], False
    if name_clash and not os.path.exists(cache_path):
        print(f"  note: a different video named '{stem}' was trained before; keeping both")
    cached, old = {}, {}
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            old = json.load(f)
        if not media_matches(old, video):
            raise ValueError("Video identity changed. Use a separate cache to analyze the replacement without overwriting saved checks.")
        for w in old.get("windows", []):
            if w.get("vlm"):
                cached[(round(w["start"], 2), round(w["end"], 2))] = w["vlm"]
    labels_path = args.labels_csv or newest([os.path.splitext(video)[0] + ".labels.csv",
                                             os.path.join(args.cache, os.path.basename(cache_path)[: -len(".analysis.json")] + ".labels.csv")])
    manual = load_labels_csv(labels_path, labels) if labels_path and os.path.exists(labels_path) else None
    if not manual and not labels_path:
        manual = [w for w in old.get("windows", []) if w.get("source") == "manual"] or None
    if manual:
        print(f"  using your labels from {labels_path or cache_path}")
        new = add_acts(args.cache, [r["act"] for r in manual if r["act"] != "oral_unspecified"],
                       os.path.basename(labels_path or cache_path))
        if new:
            print(f"  new act(s) from your labels: {', '.join(new)} (the trainer will ask you to describe them)")
            args.acts, _ = load_acts(args.cache)
            labels = list(args.acts)
    elif not args.vlm_url:
        print("  ! no --vlm-url and no labels csv; nothing to label with")
        return None

    args.vision_key = vision_key(args, video) if args.vlm_url else None
    source_id = os.path.basename(cache_path)[: -len(".analysis.json")]
    result = {"video": os.path.abspath(video), "script": os.path.abspath(script), "source_id": source_id,
              "fingerprint": fp, "trained": time.strftime("%Y-%m-%d %H:%M"),
              "window": args.window, "labels": labels, "model": args.model, "complete": False, "windows": []}
    result["media_signature"] = media_signature(video)
    if old.get("visual_id"):
        result["visual_id"] = old["visual_id"]
    if getattr(args, "specialist", None):
        result["specialist"] = args.specialist.version
    if getattr(args, "memory", None):
        import visual
        args.visual_id = result["visual_id"] = old.get("visual_id") or visual.media_id(video)
        args.memory.for_video(fp, args.visual_id)
    windows = result["windows"]

    def snapshot():
        """What's done so far. Re-running an analysed video and stopping part-way keeps the rest of the
        earlier run (its slices and vision-model answers) instead of throwing it away."""
        end = windows[-1]["end"] if windows else -1
        tail = [w for w in old.get("windows", []) if w["start"] >= end - 0.01]
        contiguous = not windows or (tail and abs(tail[0]["start"] - end) < 0.01)
        complete = bool(tail and contiguous and old.get("complete", True)
                        and all((w.get("vlm") or {}).get("vision_key") == args.vision_key
                                for w in tail if w.get("source") == "vlm"))
        return {**result, "windows": windows + tail, "complete": complete}

    try:
        analyze_windows(args, video, ext, cached, manual, labels, windows, lambda: write_json(cache_path, snapshot(), separators=(",", ":")))
    except (StopRequested, KeyboardInterrupt, SystemExit) as e:
        snap = snapshot()
        write_json(cache_path, snap, indent=1)
        write_review(args, source_id, snap["windows"])
        done = windows[-1]["end"] if windows else 0
        print(f"\n  Stopped. Saved {fmt_time(done)} of {os.path.basename(video)} ({len(windows)} slices) to {cache_path}")
        if isinstance(e, SystemExit):
            raise
        raise StopRequested() from None
    result["complete"] = True
    broken = sum(1 for w in windows if w.get("source") in ("none", "vlm") and unusable_window(w))
    if broken:
        print(f"  ! {broken} failed frame reads or malformed replies. Check the review page, then use Recheck to retry.")
    write_json(cache_path, result, indent=1)
    review = write_review(args, source_id, windows)
    counts = {}
    for w in windows:
        counts[w["act"]] = counts.get(w["act"], 0) + (w["end"] - w["start"])
    print("  labelled time: " + ", ".join(f"{k} {v:.0f}s" for k, v in sorted(counts.items(), key=lambda x: -x[1])))
    print(f"  review/correct: {review}  ->  save as {os.path.splitext(video)[0]}.labels.csv")
    return cache_path


def write_review(args, source_id, windows):
    review = os.path.join(args.cache, source_id + ".review.csv")
    with open(review, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["start", "end", "act", "confidence", "position", "notes", "motion"])
        for w in merge_windows(windows, ignore=set()):
            wr.writerow([fmt_time(w["start"]), fmt_time(w["end"]), w["act"], f"{w['confidence']:.2f}",
                         w.get("position", ""), w.get("notes", ""), describe(w.get("features"))])
    return review


def slice_bounds(first, last, window, rows=None):
    """Where the slices go: every `window` seconds, plus at every edge of your own labels, so a label you
    set (even a 2-second one) always applies exactly, whatever the detail setting."""
    grid, t = [], first
    while t < last - 1e-6:
        grid.append(round(t, 2)); t += window
    label_edges = {round(x, 2) for r in rows or [] for x in (r["start"], r["end"]) if first < x < last}
    edges = sorted(set(grid) | label_edges | {round(last, 2)})
    out = [edges[0]]
    for x in edges[1:]:
        if x - out[-1] < 0.6:                       # a sliver: keep whichever edge is one of your labels
            if x in label_edges and out[-1] not in label_edges and len(out) > 1:
                out[-1] = x
            elif x == edges[-1] and len(out) > 1:
                out[-1] = x
            continue
        out.append(x)
    return list(zip(out, out[1:]))


def label_window(w, vlm, row):
    """Give a slice its act: your label first, then the vision model's."""
    w["vlm"] = vlm
    if row:
        if vlm and row["act"] != vlm.get("act"):
            vlm = None  # retain prediction on w for scoring, omit its conflicting notes and position
        w.update(act=row["act"], confidence=1.0, source="manual",
                 notes=row.get("notes") or (vlm or {}).get("notes", ""),
                 position=row.get("position") or (vlm or {}).get("position", ""))
    elif vlm:
        w.update(act=vlm["act"], confidence=vlm["confidence"], source="vlm",
                 notes=vlm["notes"], position=vlm.get("position", ""))
    else:
        w.update(act="unknown", confidence=0.0, notes="", source="none")
    return w


def analyze_windows(args, video, ext, cached, manual, labels, windows, save):
    """Slice by slice, saving after every one that asked the vision model (that's the slow part)."""
    first, last = ext[0][0] / 1000.0, ext[-1][0] / 1000.0
    bounds = slice_bounds(first, last, args.window, manual)
    progress = getattr(args, "progress", None)
    for number, (s, e) in enumerate(bounds, 1):
        if progress:
            progress.begin(number, len(bounds), s, e, last)
        if STOP.check():
            raise StopRequested()
        # Display bounds are rounded to centiseconds. Keep both original millisecond endpoints.
        span = slice_points(ext, ext[0][0] if number == 1 else round(s*1000),
                           ext[-1][0] if number == len(bounds) else round(e*1000))
        feat = window_features(ext, s * 1000, e * 1000)
        w = {"start": round(s, 2), "end": round(e, 2), "features": feat,
             "strokes": [[int(a), round(p, 1)] for a, p in span]}
        row = best_row(manual, s, e) if manual else None
        if feat is None and not row:
            w.update(act="idle", confidence=1.0, notes="", source="auto")
            windows.append(w)
            if progress:
                progress.complete(False)
            continue
        vlm = cached.get((w["start"], w["end"]))
        # Explicit rechecks fill gaps without sending checked windows for classification.
        allow = not manual or args.vlm_notes or (not row and getattr(args, "recheck", False))
        if allow and args.vlm_url and vlm and (vlm.get("vision_key") != args.vision_key or
                                                (getattr(args, "recheck", False) and vlm.get("invalid"))):
            vlm = None
        need_vlm = args.vlm_url and not vlm and allow
        if need_vlm:
            if getattr(args, "specialist", None):
                args.motion_points = motion_points(ext, s, e)
            vlm = query_window(args, video, s, e, feat, labels)
            if vlm:
                vlm["vision_key"] = args.vision_key
        windows.append(label_window(w, vlm, row))
        checked = (getattr(args, "consensus", False) and allow and not row and vlm and vlm.get("vision_key") == args.vision_key
                   and check_consensus(args, video, w))
        if need_vlm or checked:
            save()
        if progress:
            progress.complete(bool(need_vlm or checked))


def merge_windows(windows, ignore):
    """Join consecutive windows with the same act into segments."""
    segs = []
    for w in windows:
        if w["act"] in ignore:
            continue
        if segs and segs[-1]["act"] == w["act"] and abs(segs[-1]["end"] - w["start"]) < 0.05:
            s = segs[-1]
            s["end"] = w["end"]
            s["strokes"] = s["strokes"] + [p for p in w["strokes"] if not s["strokes"] or p[0] > s["strokes"][-1][0]]
            s["confidence"] = min(s["confidence"], w["confidence"])
            if w.get("notes") and w["notes"] not in s["notes_all"]:
                s["notes_all"].append(w["notes"])
        else:
            segs.append({**w, "strokes": list(w["strokes"]), "notes_all": [w["notes"]] if w.get("notes") else []})
    for s in segs:
        f = features([tuple(p) for p in s["strokes"]], s["start"] * 1000, s["end"] * 1000)
        if not f and s.get("features") and s["features"].get("hold"):      # a hold keeps its hold description
            f = hold_features(s["end"] - s["start"], s["features"]["bottom"], s["features"]["top"])
        s["features"] = f
        s["notes"] = " / ".join(s["notes_all"][:2])
    return segs


# ----------------------------------------------------------------- build
def cut_motifs(seg, src_id, rng):
    """Chop a segment into short stroke phrases (3-8 s) that start/end on turning points."""
    pts = [tuple(p) for p in seg["strokes"]]
    motifs, i = [], 0
    short = pts and pts[-1][0] - pts[0][0] < 8000          # a short moment: one phrase covering all of it
    while i < len(pts) - (2 if short else 3):
        target = rng.uniform(3000, 8000)
        j = i + 1
        while j < len(pts) and pts[j][0] - pts[i][0] < target:
            j += 1
        if j >= len(pts):
            if not (short and i == 0):
                break
            j = len(pts) - 1
        chunk = pts[i:j + 1]
        f = features(chunk, chunk[0][0], chunk[-1][0])
        if f and len(chunk) >= (3 if short else 4):
            motifs.append({
                "id": f"{src_id}@{chunk[0][0]}",
                "rate": f["rate"], "amp": f["amp"], "center": f["center"],
                "start": round(chunk[0][1], 1),
                "strokes": [[int(b[0] - a[0]), round(b[1], 1)] for a, b in zip(chunk, chunk[1:])],
            })
        i = j
    return motifs


def wstat(vals, weights):
    tw = sum(weights) or 1.0
    m = sum(v * w for v, w in zip(vals, weights)) / tw
    sd = math.sqrt(sum(w * (v - m) ** 2 for v, w in zip(vals, weights)) / tw)
    return {"mean": round(m, 3), "std": round(sd, 3)}


def summarize_notes(args, act, notes, motion):
    if not args.summary_url or not notes:
        return None
    body = {"model": args.summary_model or args.model, "temperature": 0.3, "max_tokens": 220, "messages": [
        {"role": "system", "content": "You write compact movement notes for software that drives an adult stroker toy."},
        {"role": "user", "content":
            f"Act: {act}. Measured toy motion: {motion}.\nObservations from many video clips:\n- " +
            "\n- ".join(notes[:40]) +
            "\n\nIn 2-3 sentences, describe how this act typically moves (rhythm, depth, speed changes, pauses) and "
            "how that should translate into stroker motion. No preamble."}]}
    req = urllib.request.Request(args.summary_url.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": f"Bearer {args.api_key}"} if args.api_key else {})})
    try:
        with urllib.request.urlopen(req, timeout=args.timeout) as r:
            return json.load(r)["choices"][0]["message"]["content"].strip()[:700]
    except Exception as e:  # noqa: BLE001
        print(f"  ! summary for {act} failed: {e}", file=sys.stderr)
        return None


def load_taste(path):
    """Phrase ratings from a taste profile exported by the extension (handy-profile.json)."""
    if not path or not os.path.exists(path):
        return {}, {}
    try:
        with open(path, encoding="utf-8") as f:
            pr = json.load(f)
        pr = pr.get("profile", pr) if isinstance(pr, dict) else {}
        num = lambda d: {k: float(v) for k, v in (d or {}).items() if isinstance(v, (int, float))}
        ratings = num(pr.get("motifs"))
        # each character's style keeps its own phrase ratings: a phrase you liked with any character counts as liked
        chars = pr.get("characters") or {}
        for r in (chars.values() if isinstance(chars, dict) else chars if isinstance(chars, list) else []):
            for k, v in num(r.get("motifs") if isinstance(r, dict) else None).items():
                if v > ratings.get(k, float("-inf")) and v > 0.2:
                    ratings[k] = v
        return ratings, num(pr.get("finishers"))
    except (OSError, ValueError, AttributeError) as e:
        print(f"  ! couldn't read taste profile {path}: {e}")
        return {}, {}


def choose_motifs(act, pools, cap, previous, ratings, finishers):
    """Pick an act's phrases so earlier training isn't lost as videos are added:
    1. phrases you liked (or finished to) always stay; phrases you rejected are left out;
    2. phrases from the previous library stay, up to a fair share per video;
    3. the rest is filled evenly across videos, new ones included."""
    by_id = {m["id"]: m for p in pools.values() for m in p}
    src_of = {m["id"]: s for s, p in pools.items() for m in p}
    liked = lambda i: ratings.get(i, 0) > 0.2 or finishers.get(i, 0) > 0
    disliked = lambda i: ratings.get(i, 0) < -0.3 and not finishers.get(i)
    chosen, seen = [], set()

    def take(i):
        if i in by_id and i not in seen:
            chosen.append(by_id[i]); seen.add(i)

    keep = sorted((i for i in by_id if liked(i)), key=lambda i: -(ratings.get(i, 0) + finishers.get(i, 0)))
    for i in keep:
        take(i)
    room = max(0, cap - len(chosen))
    share = -(-cap // max(1, len(pools)))          # ceil(cap / videos)
    per_src = {}
    for i in seen:
        per_src[src_of[i]] = per_src.get(src_of[i], 0) + 1
    for i in previous:
        if room <= 0:
            break
        if i in by_id and i not in seen and not disliked(i) and per_src.get(src_of[i], 0) < share:
            take(i); per_src[src_of[i]] = per_src.get(src_of[i], 0) + 1; room -= 1
    # fill round-robin; each video's phrases in a fixed order (stable across rebuilds)
    queues = {s: [m["id"] for m in sorted(p, key=lambda m: hashlib.sha1(f"{act}/{m['id']}".encode()).hexdigest())
                  if m["id"] not in seen and not disliked(m["id"])] for s, p in pools.items()}
    while room > 0 and any(queues.values()):
        s = min((s for s in queues if queues[s]), key=lambda s: (per_src.get(s, 0), s))   # the video with fewest so far
        take(queues[s].pop(0)); per_src[s] = per_src.get(s, 0) + 1; room -= 1
    stats = {"liked": len(keep), "previous": sum(1 for i in previous if i in seen), "total": len(chosen),
             "rejected": sum(1 for i in by_id if disliked(i))}
    return chosen, stats


def build(args):
    ignore = IGNORE_DEFAULT | set(x.strip().lower() for x in (args.ignore or "").split(",") if x.strip())
    files = []
    for p in args.analyses:
        files += glob.glob(os.path.join(glob.escape(p), "*.analysis.json")) if os.path.isdir(p) else glob.glob(p)
    if not files:
        sys.exit("no *.analysis.json files given")
    if getattr(args, "complete_only", False):      # leave out videos that were stopped part-way
        keep = []
        for path in files:
            try:
                with open(path, encoding="utf-8") as f:
                    if json.load(f).get("complete") is False:
                        continue
            except (OSError, ValueError):
                pass
            keep.append(path)
        files = keep
        if not files:
            sys.exit("no finished videos to build from yet")
    acts_dir = next((p for p in args.analyses if os.path.isdir(p)), DEFAULT_CACHE)
    acts = load_acts(acts_dir)[0]
    per_act, unfinished = {}, 0
    consensus = getattr(args, "consensus", False)
    additions = {}
    refiner = getattr(args, "refiner", None)
    sequence = getattr(refiner,"sequence",False)
    if sequence:
        import sequence28
        recovered_rows = {}
    if refiner:
        import visual
        refiner.fit(sorted(files))
    extra_seconds = 0.0
    for file_number, path in enumerate(files, 1):
        with open(path, encoding="utf-8") as f:
            a = json.load(f)
        src = a.get("source_id") or os.path.splitext(os.path.basename(a["video"]))[0]
        if a.get("complete") is False:
            unfinished += 1
        personal = []
        if refiner:
            refiner.emit(f"Checking saved predictions · video {file_number} of {len(files)}")
            changes = refiner.apply(path, a)
            if sequence and changes:
                decisions = refiner.report["decisions"][-len(changes):]
                recovered_rows = {visual.bounds(d):d for d in decisions}
            for w in a["windows"]:
                label = changes.get(visual.bounds(w))
                if (label and w.get("source") in ("vlm", "none")
                        and (not inference_conflict(w, label) or
                             (hasattr(refiner, "admits") and refiner.admits(w, label)))):
                    personal.append(dict(w, act=label, confidence=.7, notes="", position="", refined=True))
                    # Keep neighboring phrases separate and block padding across this boundary.
                    w.update(act="unknown", confidence=0, source="refined")
        all_pts, last = [], None                      # the whole script's turning points, for context
        for w in a["windows"]:
            for p in w.get("strokes", []):
                if last is None or p[0] > last:
                    all_pts.append(p); last = p[0]
        # leave out only the slices the model was unsure about (not your labels), then join the rest:
        # one unsure slice must not throw away the whole stretch around it
        sure = [w if w.get("source") == "manual" or (
                    w.get("confidence", 0) >= args.min_confidence and not legacy_risk(w)) else {**w, "act": "unknown"}
                for w in a["windows"]]
        excluded = [(w["start"] * 1000, w["end"] * 1000) for w in sure if w["act"] in ignore]
        segments = merge_windows(sure, ignore)
        if personal:
            if sequence:
                # One recovered decision per phrase. Never borrow motion from a neighbor.
                for w in personal:
                    w["_decision"] = recovered_rows[visual.bounds(w)]
                    segments.extend(merge_windows([w],ignore))
            else:
                segments.extend(merge_windows(personal, ignore))
        if consensus:
            segments.extend(consensus_segments(a["windows"], ignore, additions, args.min_confidence))
        for seg in segments:
            secs = seg["end"] - seg["start"]
            if secs < 2:
                continue
            if seg.get("refined"):
                if not seg["features"] or seg["features"].get("hold"):
                    continue
            elif consensus and seg.get("consensus"):
                # Never borrow surrounding motion for inferred labels.
                if not seg["features"] or seg["features"].get("hold"):
                    continue
                extra_seconds += secs
            elif not seg["features"] or seg["features"].get("hold"):
                # a short moment (a gag at the base, a lick): include the moves into and out of it
                s0, e0 = seg["start"] * 1000 - 1500, seg["end"] * 1000 + 1500
                for lo, hi in excluded:
                    if hi <= seg["start"] * 1000:
                        s0 = max(s0, hi)
                    elif lo >= seg["end"] * 1000:
                        e0 = min(e0, lo)
                padded = [p for p in all_pts if s0 <= p[0] <= e0]
                f = features([tuple(p) for p in padded], padded[0][0], padded[-1][0]) if len(padded) >= 3 else None
                if f:
                    seg = {**seg, "strokes": padded, "features": {**f, "seconds": round(secs, 2)}}
            if not seg["features"]:
                continue
            per_act.setdefault(seg["act"], []).append((src, seg))

    previous = {}
    if os.path.exists(args.out):    # the last library: its phrases are kept where they still fit
        try:
            with open(args.out, encoding="utf-8") as f:
                previous = {a: [m["id"] for m in e.get("motifs", [])] for a, e in json.load(f).get("acts", {}).items()}
        except (OSError, ValueError, AttributeError):
            previous = {}
    taste = getattr(args, "taste", None)
    if taste is None and os.path.exists(os.path.join(ROOT, "handy-profile.json")):
        taste = os.path.join(ROOT, "handy-profile.json")
    ratings, finishers = load_taste(taste)
    if ratings or finishers:
        print(f"Using your taste profile: {len(ratings)} rated phrases, {len(finishers)} you finished to")

    # where in each video you liked / rejected phrases: those stretches count more / less in each act's feel
    rated = {}
    for mid in set(ratings) | set(finishers):
        src, _, at = mid.rpartition("@")
        at = re.sub(r"~auto-[a-f0-9]{16}$", "", at)
        if at.isdigit():
            r = ratings.get(mid, 0)
            rated.setdefault(src, []).append((int(at) / 1000.0, 1.0 if finishers.get(mid) or r > 0.2 else -0.5 if r < -0.3 else 0.0))

    def taste_weight(src, seg):
        w = 1.0 + sum(v for t, v in rated.get(src, []) if seg["start"] - 1 <= t < seg["end"])
        return max(0.25, min(4.0, w))

    lib = {"version": 1, "created": time.strftime("%Y-%m-%d %H:%M"), "sources": len(files), "acts": {}}
    leaned = 0
    for act, segs in sorted(per_act.items()):
        fs = [s["features"] for _, s in segs]
        tw = [taste_weight(src, s) for src, s in segs]
        leaned += any(abs(x - 1) > 1e-9 for x in tw)
        wts = [f["seconds"] * x for f, x in zip(fs, tw)]
        entry = {k: wstat([f[k] for f in fs], wts) for k in ("rate", "amp", "center", "top", "bottom", "velocity")}
        for k in ("irregularity", "asym", "pause_frac", "amp_std"):
            entry[k] = wstat([f[k] for f in fs], wts)["mean"]
        entry["seconds"] = round(sum(f["seconds"] for f in fs), 1)
        entry["segments"] = len(segs)
        entry["videos"] = len({src for src, _ in segs})
        entry["positions"] = sorted({s.get("position", "") for _, s in segs if s.get("position")})[:6]
        mean_feat = {k: (v["mean"] if isinstance(v, dict) else v) for k, v in entry.items()
                     if k in ("rate", "amp", "center", "top", "bottom", "irregularity", "asym", "pause_frac", "amp_std")}
        mean_feat.update(trend=0, seconds=entry["seconds"], velocity=entry["velocity"]["mean"])
        entry["motion"] = describe(mean_feat)
        notes = [n for _, s in sorted(segs, key=lambda x: -x[1]["confidence"]) for n in s["notes_all"] if n]
        entry["notes"] = notes[:5]
        observed = summarize_notes(args, act, notes, entry["motion"]) or (notes[0] if notes else "")
        definition = (acts.get(act) or {}).get("description", "").strip()
        if act == "oral_unspecified" and not definition:
            definition = "Oral contact with mixed or unresolved depth."
        entry["definition"] = definition
        # the chat AI reads this: your definition first, so it knows when to use the act
        entry["description"] = (definition + (" Seen in training: " + observed if observed else "")).strip() if definition else observed
        # phrases: cut per segment, seeded so their IDs (and your ratings of them) never change
        pools, recovered, confirmed = {}, [], set()
        for src, s in segs:
            seg_rng = random.Random(f"{src}@{s['start']}")
            motifs = cut_motifs(s, src, seg_rng)
            if consensus and (s.get("consensus") or s.get("refined")):
                for motif in motifs:
                    tag = hashlib.sha256(json.dumps([act, motif["start"], motif["strokes"]]).encode()).hexdigest()[:16]
                    motif["id"] += "~auto-" + tag
            if sequence and s.get("refined"):
                recovered.extend(motifs)
                s["_decision"]["phrases"] = [m["id"] for m in motifs]
                if s["_decision"]["verified"]:
                    confirmed.update(s["_decision"]["phrases"])
            pools.setdefault(src, []).extend(motifs)
        entry["motifs"], entry["_stats"] = choose_motifs(act, pools, args.max_motifs, previous.get(act, []), ratings, finishers)
        if sequence and recovered:
            entry["motifs"] = sequence28.retain(entry["motifs"], recovered, args.max_motifs,
                                                ratings, finishers, previous.get(act,[]), confirmed)
            selected = {m["id"] for m in entry["motifs"]}
            for _, seg in segs:
                if seg.get("refined"):
                    d = seg["_decision"]
                    d["retained"] = bool(selected.intersection(d["phrases"]))
        lib["acts"][act] = entry

    stats = {a: e.pop("_stats") for a, e in lib["acts"].items()}
    if not lib["acts"]:
        sys.exit("No usable acts. Review uncertain labels or check the model output. Existing library left untouched.")
    if consensus:
        lib["consensus"] = dict(version=CONSENSUS_VERSION, eligible_windows=additions,
                                included_seconds=round(extra_seconds, 2))
        print(f"Consensus: {sum(additions.values())} eligible windows, {extra_seconds:.2f} usable seconds added.")
    if refiner:
        refiner.check()
        if sequence:
            sequence28.finalize(refiner.report)
        lib["refinement"] = {k: v for k, v in refiner.report.items() if k not in ("decisions", "queue", "blocked")}
    # Publish only complete files, including the one-step backup.
    dest = os.path.abspath(args.out)
    with tempfile.TemporaryDirectory(dir=os.path.dirname(dest)) as tmpdir:
        staged = os.path.join(tmpdir, "library")
        write_json(staged, lib, separators=(",", ":"))
        if os.path.isfile(dest):
            backup = os.path.join(tmpdir, "previous")
            shutil.copyfile(dest, backup)
            os.replace(backup, dest + ".previous")
        if refiner:
            refiner.check()
        os.replace(staged, dest)
    print(f"\nWrote {args.out} ({os.path.getsize(args.out) / 1024:.0f} KB) from {len(files)} trained video(s)"
          + (f", {unfinished} not finished yet (included as far as they got)" if unfinished else "") + "\n")
    print(f"{'act':<18}{'time':>7}{'vids':>6}{'phrases':>8}  {'kept':<22}motion")
    for act, e in lib["acts"].items():
        st_ = stats[act]
        kept = f"{st_['liked']} liked, {st_['previous']} earlier"
        print(f"{act:<18}{e['seconds']:>6.0f}s{e['videos']:>6}{len(e['motifs']):>8}  {kept:<22}{e['motion']}")
    if leaned:
        print(f"\n{leaned} act(s) lean toward the parts you liked (and away from the parts you rejected).")
    left_out = sum(s_["rejected"] for s_ in stats.values())
    if left_out:
        print(f"\n{left_out} phrase(s) you rejected with 👎 were left out.")
    thin = [a for a, e in lib["acts"].items() if e["seconds"] < 120]
    if thin:
        print(f"\nTip: {', '.join(thin)} have under 2 minutes of examples; add more for better variety.")
    return lib.get("consensus")



# ----------------------------------------------------------------- review page
def analysis_files(cache):
    return {os.path.basename(p)[: -len(".analysis.json")]: p
            for p in sorted(glob.glob(os.path.join(glob.escape(cache), "*.analysis.json")))}


MEDIA_ERRORS = {
    "changed": "The saved video changed. Recheck the original pair before retrying.",
    "duplicate": "Multiple matching videos. Choose a narrower folder containing just the intended pair.",
    "mismatch": "The matching script is missing or different. Put the original .funscript beside the video.",
    "inaccessible": "Reconnect the share or select an accessible video folder.",
    "missing": "Check whether the video has been deleted or moved. Choose the folder containing the pair."
}


def media_signature(video):
    """Path-independent sample. Bound share I/O to 320 KiB per file."""
    size = os.stat(video).st_size
    block = 65536
    h = hashlib.sha256(str(size).encode())
    with open(video, "rb") as f:
        if size <= 5 * block:
            h.update(f.read())
        else:
            for i in range(5):
                f.seek((size - block) * i // 4)
                h.update(f.read(block))
    return "sample-v1:" + h.hexdigest()


def media_matches(data, video):
    if data.get("media_signature"):
        return media_signature(video) == data["media_signature"]
    # Reconstruct an old path-bound key with the candidate's size and timestamp.
    if not data.get("visual_id"):
        return True
    import visual
    return visual.media_id(video, data.get("video")) == data["visual_id"]


def resolve_media(data, folder=None, index=None):
    """Prefer the recorded file. Require a unique matching pair for a move."""
    saved = data.get("video") or ""
    status = "missing"
    if not saved:
        return None, status
    try:
        if os.path.isfile(saved):
            if media_matches(data, saved):
                return saved, "ok"
            status = "changed"
    except OSError:
        status = "inaccessible"
    if folder and (index is None or index.get("root") != os.path.abspath(folder)):
        try:
            check_folder(folder)
        except ValueError:
            return None, "inaccessible"
    if not folder:
        if status == "missing" and (folder or (os.path.dirname(saved) and not os.path.isdir(os.path.dirname(saved)))):
            status = "inaccessible"
        return None, status
    if index is None:
        index = {}
    root = os.path.abspath(folder)
    if index.get("root") != root:
        files, scripts = {}, {}
        for parent, _, names in os.walk(root):
            if STOP.check():
                raise StopRequested()
            for name in names:
                if name.lower().endswith(VIDEO_EXT):
                    files.setdefault(os.path.normcase(name), []).append(os.path.join(parent, name))
                elif name.lower().endswith(".funscript"):
                    scripts.setdefault(script_key(name), []).append(os.path.join(parent, name))
        index.update(root=root, files=files, scripts=scripts)
    matches = []
    expected = stored_fingerprint(data)
    for video in index["files"].get(os.path.normcase(os.path.basename(saved)), []):
        if os.path.islink(video):
            continue
        try:
            if not media_matches(data, video):
                status = "changed"
                continue
            stem = os.path.splitext(video)[0]
            candidates = [stem + ".funscript", stem + ".Funscript", video + ".funscript"]
            if data.get("script"):
                candidates.append(os.path.join(os.path.dirname(video), os.path.basename(data["script"])))
            pair = index["scripts"].get(script_key(os.path.basename(video)), [])
            if len(pair) == 1 and not any(os.path.isfile(x) for x in candidates):
                candidates.extend(pair)
            for script in dict.fromkeys(candidates):
                if not os.path.isfile(script) or os.path.islink(script):
                    continue
                try:
                    pts = load_funscript(script)
                    if len(pts) >= 4 and fingerprint(extrema(pts)) == expected:
                        matches.append(video)
                        break
                except (ValueError, TypeError, KeyError, AttributeError):
                    continue
            else:
                if status == "missing":
                    status = "mismatch"
        except OSError:
            status = "inaccessible"
    if len(matches) > 1:
        return None, "duplicate"
    return (matches[0], "ok") if matches else (None, status)


def find_video(a, training_dir):
    path, _ = resolve_media(a, training_dir)
    return path


def act_norms(cache):
    """Typical speed and depth of each act across all your training (to spot unusual examples)."""
    norms = {}
    for act, p in act_profile(cache).items():
        rates = [f["rate"] for f, _ in p["feats"] if not f.get("hold")]
        cents = [f["center"] for f, _ in p["feats"]]
        if len(rates) >= 5:
            norms[act] = (st.mean(rates), max(0.25, st.pstdev(rates)), st.mean(cents), max(8.0, st.pstdev(cents)), len(p["segments"]))
        else:
            norms[act] = (None, None, None, None, len(p["segments"]))
    return norms


def inference_conflict(w, label):
    """Final gate for *new* visual inferences. Never reinterpret a human check."""
    import hybrid
    a = w.get("vlm") or {}
    h = a.get("hybrid") or {}
    reason = str(a.get("reason", "")).lower()
    if a.get("invalid") or provisional(w):
        return "invalid_evidence"
    if "change" in reason or "different activity" in reason or a.get("changed"):
        return "activity_change"
    if label == "titjob" and not supports(a.get("verification") or [], "between_breasts"):
        return "chest_unverified"
    if label not in CONTACTS:
        return None
    contacts = a.get("contacts") or []
    if contacts and not supports(contacts, CONTACTS[label]):
        return "contact_conflict"
    winner = h.get("winner")
    if winner in hybrid.FAMILIES and label not in hybrid.FAMILIES[winner]:
        return "specialist_conflict"
    oral = label in hybrid.ORAL
    if not oral and label not in hybrid.POSES.values():
        return None
    obs = h.get("observations") or []
    times = h.get("times") or []
    failure = "depth_unconfirmed" if oral else "position_unconfirmed"
    if (not a.get("vision_key") or not contacts or len(obs) < 2 or len(obs) != len(times)
            or any(type(x) not in (int, float) or not math.isfinite(x) for x in times)
            or len(set(times)) != len(times) or "other" in obs):
        return failure
    if oral:
        if ("depth" in reason or h.get("depth_reason") or "obscured" in reason
                or not set(obs) <= {"near_base", "partial", "hidden"}):
            return failure
        depth = h.get("depth") or {}
        summary = dict(winner=winner, bj_support=h.get("bj_support", 0))
        decided, _ = hybrid.decide(label, summary, obs, {"strong": depth.get("strong") is True})
        if decided != label:
            return failure
    elif ("posture" in reason or "position" in reason or hybrid.POSES.get(hybrid.majority(obs)) != label
          or any(o != "hidden" and hybrid.POSES.get(o) != label for o in obs)):
        return failure
    return None


def context_suggestions(rows):
    """A single gap, never a chain. Suggestions do not teach or modify an export."""
    out = {}
    for left, w, right in zip(rows, rows[1:], rows[2:]):
        label = left["act"]
        if (label != right["act"] or label not in CONTACTS or w["act"] != "unknown"
                or w.get("source") != "vlm" or not .6 <= w["end"] - w["start"] <= 4
                or abs(left["end"] - w["start"]) > .01 or abs(right["start"] - w["end"]) > .01):
            continue
        if not (w.get("vlm") or {}).get("hybrid"):
            continue
        import hybrid
        if any(r.get("source") != "manual" and (r.get("confidence", 0) < .75 or
               not (r.get("vlm") or {}).get("vision_key") or inference_conflict(r, label)) for r in (left, right)):
            continue
        a = w.get("vlm") or {}
        h = a.get("hybrid") or {}
        if (not a.get("vision_key") or a.get("invalid") is not False or a.get("act") != "unknown"
                or label not in hybrid.FAMILIES.get(h.get("winner"), set())
                or not supports(a.get("contacts") or [], CONTACTS[label])):
            continue
        why = inference_conflict(w, label)
        detail = "Both neighbors and the visible contact agree. Check the gap."
        if why in ("depth_unconfirmed", "position_unconfirmed"):
            label = "oral_unspecified" if why == "depth_unconfirmed" else "intercourse"
            detail = "Contact and neighbors agree. Depth or position remains unresolved."
        elif why:
            continue
        out[w["start"], w["end"]] = dict(label=label, kind="context", detail=detail)
    return out


def legacy_risk(w):
    return (w.get("act") == "titjob" and w.get("source") != "manual"
            and not supports((w.get("vlm") or {}).get("verification") or [], "between_breasts"))


def attention(seg, norms, acts):
    """Why a stretch is worth a look: the model was unsure, the motion is unusual for that act, or the act is new."""
    why, f, act = [], seg.get("features") or {}, seg["act"]
    if act in ("idle",):
        return why
    trace = (seg.get("vlm") or {}).get("hybrid") or {}
    if seg.get("source") == "vlm" and provisional(seg):
        return ["Timing changed • review or retry"]
    if seg.get("source") == "vlm" and trace.get("review"):
        why.append(trace["review"])
    if legacy_risk(seg):
        why.append("old prediction excluded until checked")
    if seg.get("source") == "vlm" and seg.get("confidence", 1) < 0.6:
        why.append("model unsure")
        answer = seg.get("vlm") or {}
        if answer.get("reason"):
            why.append(f"{answer.get('candidate', 'unknown')}: {answer['reason']}")
    if seg.get("source") != "manual" and act == "unknown" and seg.get("retry_reason"):
        why.append("Retry • " + seg["retry_reason"])
    if seg.get("source") != "manual" and (seg.get("vlm") or {}).get("personal_route"):
        why.append("Local visual match • skipped LM Studio")
    if recovered(seg):
        why.append("Recovered on retry")
    if seg.get("source") in (None, "none") or act == "unknown":
        why.append("not labelled")
    n = norms.get(act)
    if n and n[0] is not None and f and not f.get("hold"):
        if abs(f["rate"] - n[0]) / n[1] > 2 or abs(f["center"] - n[2]) / n[3] > 2:
            why.append(f"unusual for {act}")
    if act in acts and not acts[act]["builtin"] and (n is None or n[4] < 3):
        why.append("new act: few examples")
    return why


def taste_marks(source_id, root):
    """Parts of this video whose phrases you rated in the extension (from an exported handy-profile.json)."""
    prof = newest([os.path.join(root, "handy-profile.json"), os.path.join(root, "training", "handy-profile.json")])
    ratings, finishers = load_taste(prof)
    if not ratings and not finishers:
        return []
    lengths = {}
    for filename in ("motion_library.personal-028.json", "motion_library.personal-027.json", "motion_library.personal-026.json", "motion_library.personal.json", "motion_library.adaptive.json", "motion_library.refined.json", "motion_library.consensus.json", "motion_library.json"):
        try:
            with open(os.path.join(root, filename), encoding="utf-8") as f:
                for e in json.load(f).get("acts", {}).values():
                    for m in e.get("motifs", []):
                        lengths[m["id"]] = sum(d for d, _ in m["strokes"])
        except (OSError, ValueError):
            pass
    marks = []
    for mid in set(ratings) | set(finishers):
        src, _, at = mid.rpartition("@")
        at = re.sub(r"~auto-[a-f0-9]{16}$", "", at)
        if src != source_id or not at.isdigit():
            continue
        start = int(at) / 1000.0
        end = start + lengths.get(mid, 5000) / 1000.0
        if finishers.get(mid):
            kind = "finish"
        elif ratings.get(mid, 0) > 0.2:
            kind = "love"
        elif ratings.get(mid, 0) < -0.3:
            kind = "nope"
        else:
            continue
        marks.append({"start": round(start, 2), "end": round(end, 2), "kind": kind, "score": round(ratings.get(mid, 0), 2)})
    return sorted(marks, key=lambda m: m["start"])


def recovered(w):
    # A retry can refresh an invalidated unknown without resolving it.
    a = w.get("vlm") or {}
    return bool(w.get("source") == "vlm" and a.get("retry_model") and not a.get("saved_contact") and not a.get("invalid")
                and a.get("act") == w.get("act") and w.get("act") not in IGNORE_DEFAULT
                and w.get("confidence",0) >= .6 and not provisional(w))


def analysis_stamp(cache):
    files = []
    for sid,path in analysis_files(str(cache)).items():
        st = os.stat(path)
        files.append((sid,st.st_size,st.st_mtime_ns))
    return hashlib.sha256(json.dumps(files).encode()).hexdigest()


def review_hints(cache,sid):
    hints = {}
    try:
        import release26
        from pathlib import Path
        version = release26.active(Path(cache))
        active = f"personal-review-{version}.json" if version else "personal-review.json"
        with open(os.path.join(cache, active),encoding="utf-8") as f:
            saved = json.load(f)
        if saved.get("stamp") == analysis_stamp(cache):
            for h in saved["videos"].get(sid,[]):
                if saved.get("version") == 4:
                    if not h.get("candidate") and h.get("current") != "unknown":
                        continue
                    h["v26"] = True
                hints[h["start"],h["end"]] = h
    except (OSError,ValueError,KeyError,TypeError):
        pass
    return hints


def adaptive_changes(cache, sid):
    """Only surface decisions tied to the same cache revision and original row."""
    try:
        with open(os.path.join(cache,"adaptive.json"),encoding="utf-8") as f:
            saved = json.load(f)
        if saved.get("stamp") == analysis_stamp(cache):
            return {(d["start"],d["end"]): d for d in saved.get("decisions", [])
                    if d.get("source")==sid+".analysis.json"}
    except (OSError,ValueError,KeyError,TypeError):
        pass
    return {}


def review_segments(windows, longest=30.0, separate=()):
    """Rows for the review page: like merge_windows, but a row also breaks where the label's source or the
    model's certainty changes, and no row is longer than `longest` seconds, so nothing gets buried."""
    groups = []
    for w in windows:
        key = (w["act"], w.get("source"), legacy_risk(w), w.get("source") == "vlm" and w.get("confidence", 1) < 0.6,
               (w.get("vlm") or {}).get("reason"), (w.get("vlm") or {}).get("candidate"))
        g = groups[-1] if groups else None
        if (g and not recovered(w) and not recovered(g[1][-1])
                and (w["start"],w["end"]) not in separate
                and (g[1][-1]["start"],g[1][-1]["end"]) not in separate
                and not evidence_text(w) and not evidence_text(g[1][-1]) and g[0] == key
                and abs(g[1][-1]["end"] - w["start"]) < 0.05 and w["end"] - g[1][0]["start"] <= longest):
            g[1].append(w)
        else:
            groups.append((key, [w]))
    return [merge_windows(ws, ignore=set())[0] for _, ws in groups]


def unknown_reason(w):
    if w.get("act") != "unknown":
        return ""
    if w.get("source") == "manual":
        return "Manually marked unknown"
    if provisional(w):
        return "Earlier prediction used different timing"
    answer = w.get("vlm") or {}
    reason = answer.get("reason", "")
    if not answer:
        return "Missing prediction or failed frame read"
    if reason.startswith("specialist suggests"):
        return "Classifier and vision model disagree"
    if reason.startswith("posture suggests"):
        return "Posture readings disagree"
    return reason or "No recorded reason"


def shortlist(rows, features, limit=12):
    """A small teaching batch. Collapse repeated views and avoid drilling a single scene."""
    def priority(r):
        pred = r.get("personal", {})
        if pred.get("label") and pred["label"] != r["act"]:
            return 5
        if pred.get("novel"):
            return 4
        if r["act"] == "unknown":
            return 3
        if r.get("attention"):
            return 2
        return 1
    candidates = [r for r in rows if r.get("source") != "manual" and r["act"] != "idle"]
    chosen, descriptors = [], []
    # Reserve one slot for an ordinary example to check for blind spots.
    ranked = sorted(candidates, key=priority, reverse=True)
    if ranked and priority(ranked[-1]) == 1:
        ranked.insert(limit-1, ranked.pop())
    for r in ranked:
        if any(abs(old["start"]-r["start"]) < 12 for old in chosen):
            continue
        x = features.get((round(r['start']*100), round(r['end']*100)))
        if x is not None:
            if any((x ^ y).bit_count() < 2048*.08 for y in descriptors):
                continue
            descriptors.append(x)
        r["practice"] = True
        chosen.append(r)
        if len(chosen) >= limit:
            break


def review_data(cache, training_dir, root, sid, memory=None):
    path = analysis_files(cache).get(sid)
    with open(path, encoding="utf-8") as f:
        a = json.load(f)
    acts, _ = load_acts(cache)
    norms = act_norms(cache)
    context = context_suggestions(a["windows"])
    if context or any(w.get("act") == "oral_unspecified" or broad_suggestion(w) for w in a["windows"]):
        acts.setdefault("oral_unspecified", {"description": "Oral contact with mixed or unresolved depth.", "builtin": True})
    segs = []
    hints = review_hints(cache,sid)
    adaptive = adaptive_changes(cache,sid)
    for g in review_segments(a["windows"], separate=hints.keys() | adaptive.keys()):
        correction = adaptive.get((g["start"],g["end"]))
        if correction and (g.get("source")=="manual" or g["act"]!=correction["original"]):
            correction = None
        hint = hints.get((g["start"],g["end"]))
        if hint and (g.get("source")=="manual" or g["act"]!=hint["current"]):
            hint = None
        segs.append({"start": g["start"], "end": g["end"], "act": g["act"], "confidence": round(g.get("confidence", 0), 2),
                     "source": g.get("source"), "notes": g.get("notes", ""), "position": g.get("position", ""),
                     "recovered": recovered(g), "lastRetry": recovered(g) and
                         bool(a.get("last_retry") and a["last_retry"]==g.get("recovered_batch")),
                     "learned": hint, "adaptive": correction and correction["label"],
                     "unknownReason": unknown_reason(g), "broad": broad_suggestion(g) or context.get((g["start"], g["end"])),
                     "motion": describe(g.get("features")), "evidence": evidence_text(g), "attention": attention(g, norms, acts)})
    features = {}
    if memory:
        import visual
        features = memory.features(memory.source(a))
        original = {visual.bounds(w):w for w in a["windows"]}
        for g in segs:
            if g["source"] == "manual" or g["act"] == "idle":
                continue
            pred = memory.head.predict(features.get(visual.bounds(g)))
            if pred:
                g["personal"] = pred
                if pred.get("label") and pred["label"] != g["act"]:
                    conflict = inference_conflict(original.get(visual.bounds(g), g), pred["label"])
                    if conflict:
                        g["attention"].append("Check visual suggestion · " + conflict.replace("_", " "))
    shortlist(segs, features)
    video, status = resolve_media(a, training_dir)
    return {"id": sid, "hasBatch": bool(a.get("last_retry")), "mediaError": MEDIA_ERRORS.get(status), "name": os.path.basename(a.get("video", sid)), "video": bool(video),
            "playable_guess": bool(video) and video.lower().endswith((".mp4", ".m4v", ".webm", ".mov", ".mkv")),
            "window": a.get("window", 10.0), "complete": a.get("complete", True), "reviewed": a.get("reviewed"),
            "learning": memory.report if memory else None,
            "segments": segs, "strokes": stored_ext(a),
            "acts": [{"name": n, "description": x["description"], "builtin": x["builtin"]} for n, x in acts.items()],
            "taste": taste_marks(sid, root)}


def review_list(cache, training_dir):
    out, index = [], {}
    for sid, path in analysis_files(cache).items():
        try:
            with open(path, encoding="utf-8") as f:
                a = json.load(f)
        except (OSError, ValueError):
            continue
        segs = review_segments(a["windows"])
        video, status = resolve_media(a, training_dir, index)
        out.append({"id": sid, "name": os.path.basename(a.get("video", sid)), "video": bool(video),
                    "mediaStatus": status, "mediaError": MEDIA_ERRORS.get(status),
                    "reviewed": a.get("reviewed"), "complete": a.get("complete", True),
                    "minutes": round((a["windows"][-1]["end"] - a["windows"][0]["start"]) / 60, 1) if a["windows"] else 0,
                    "unknown": sum(retryable(w) for w in a["windows"]),
                    "recovered": sum(recovered(w) for w in a["windows"]),
                    "recoverable": sum(retryable(w) and not provisional(w) and preserve_contact(w.get("vlm")) is not w.get("vlm")
                                       for w in a["windows"]),
                    "unsure": sum(1 for g in segs if g.get("source") == "vlm" and g.get("confidence", 1) < 0.6)})
    # videos still in the training folder and not reviewed come first
    return sorted(out, key=lambda v: (not v["video"], bool(v["reviewed"]), v["name"].lower()))


def save_review(cache, sid, rows):
    """Save labels from the review page: kept in the training folder, applied to the analysis at once."""
    path = analysis_files(cache)[sid]
    clean = []
    for r in rows:
        act = act_name(r.get("act"))
        if not act or act == "idle":
            continue
        start, end = float(r["start"]), float(r["end"])
        if end - start >= 0.3:
            clean.append({"start": round(start, 2), "end": round(end, 2), "act": act, "notes": str(r.get("notes", ""))[:600], "position": ""})
    new = add_acts(cache, [r["act"] for r in clean if r["act"] != "oral_unspecified"], "review page")
    write_labels_csv(os.path.join(cache, sid + ".labels.csv"), clean)
    with open(path, encoding="utf-8") as f:
        a = json.load(f)
    write_json(path, relabel(a, clean), indent=1)
    write_review(argparse.Namespace(cache=cache), sid, a["windows"])
    return new


class ReviewServer:
    """A small local web server for the review page (only reachable from this computer)."""

    def __init__(self, cache, training_dir, root=ROOT, port=0, desktop=None):
        import http.server
        import socketserver
        self.cache, self.training_dir, self.root = cache, training_dir, root
        srv = self
        # Frame scrubbing can trigger many requests. Reuse a short-lived directory
        # listing for this root, but verify the chosen file and script on every read.
        self.listing = {}
        self.listed_at = 0

        def playback(data):
            folder = srv.training_dir
            now = time.monotonic()
            if now - srv.listed_at > 30 or srv.listing.get("root") != (os.path.abspath(folder) if folder else None):
                srv.listing, srv.listed_at = {}, now
            return resolve_media(data, folder, srv.listing)[0]

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, code, body, ctype="application/json", extra=None):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Frame-Options", "DENY")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                try:
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

            def do_GET(self):
                from urllib.parse import urlparse, parse_qs, unquote
                if desktop:
                    if not desktop.allowed(self):
                        return self.send(403, {"error": "Open the local trainer link."})
                    if self.path == "/trainer":
                        return self.send(200, desktop.page(), "text/html; charset=utf-8")
                u = urlparse(self.path)
                parts = [unquote(p) for p in u.path.strip("/").split("/")]
                try:
                    if u.path in ("/", "/index.html"):
                        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "review.html"), "rb") as f:
                            return self.send(200, f.read(), "text/html; charset=utf-8")
                    if desktop and parts == ["api","learning"]:
                        return self.send(200, dict(refreshing=desktop.refreshing,background=desktop.background))
                    if parts[:2] == ["api", "videos"]:
                        return self.send(200, review_list(srv.cache, srv.training_dir))
                    if parts[:2] == ["api", "video"] and len(parts) == 3:
                        return self.send(200, review_data(srv.cache, srv.training_dir, srv.root, parts[2],
                                                          getattr(desktop, "memory", None)))
                    if parts[:2] == ["api", "frame"] and len(parts) == 3:
                        a = json.load(open(analysis_files(srv.cache)[parts[2]], encoding="utf-8"))
                        v = playback(a)
                        img = grab_frame(v, float(parse_qs(u.query).get("t", ["0"])[0]), 640) if v else None
                        return self.send(200, img, "image/jpeg") if img else self.send(404, {"error": "no frame"})
                    if parts[0] == "media" and len(parts) == 2:
                        a = json.load(open(analysis_files(srv.cache)[parts[1]], encoding="utf-8"))
                        return self.media(playback(a))
                except (KeyError, OSError, ValueError) as e:
                    return self.send(404, {"error": str(e)})
                self.send(404, {"error": "not found"})

            def media(self, path):
                if not path:
                    return self.send(404, {"error": "video not available"})
                import mimetypes
                size = os.path.getsize(path)
                ctype = mimetypes.guess_type(path)[0] or "video/mp4"
                rng = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
                start, end = 0, size - 1
                if rng:
                    if rng.group(1):
                        start = int(rng.group(1))
                        end = int(rng.group(2)) if rng.group(2) else size - 1
                    else:
                        start = max(0, size - int(rng.group(2) or 0))
                end = min(end, size - 1, start + 8 * 1024 * 1024 - 1)       # serve in 8 MB pieces
                self.send_response(206 if rng else 200)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(end - start + 1))
                if rng:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                try:
                    self.end_headers()
                    with open(path, "rb") as f:
                        f.seek(start)
                        left = end - start + 1
                        while left > 0:
                            chunk = f.read(min(65536, left))
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            left -= len(chunk)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

            def do_POST(self):
                if desktop:
                    if not desktop.allowed(self):
                        return self.send(403, {"error": "Open the local trainer link."})
                    if self.path == "/trainer":
                        return desktop.command(self)
                    with desktop.lock:
                        if desktop.busy:
                            return self.send(409, {"error": "Wait for training to finish before saving edits."})
                        return self.save_edits()
                return self.save_edits()

            def save_edits(self):
                from urllib.parse import unquote
                parts = [unquote(p) for p in self.path.strip("/").split("/")]
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0) or b"{}")
                    if parts[:2] == ["api", "labels"] and len(parts) == 3:
                        new = save_review(srv.cache, parts[2], body.get("rows", []))
                        if desktop:
                            desktop.learn()
                            desktop.queue_learning()
                        return self.send(200, {"ok": True, "new_acts": new, "refreshing": bool(desktop and desktop.refreshing),
                            "video": review_data(srv.cache, srv.training_dir, srv.root, parts[2],
                                                 getattr(desktop, "memory", None))})
                    if parts[:2] == ["api", "acts"]:
                        name = act_name(body.get("name"))
                        if not name or name in IGNORE_DEFAULT:
                            return self.send(400, {"error": "Pick another name."})
                        acts, _ = load_acts(srv.cache)
                        acts.setdefault(name, {"description": "", "builtin": False, "added": time.strftime("%Y-%m-%d"), "from": "review page"})
                        if body.get("description") is not None:
                            acts[name]["description"] = str(body["description"])[:1000]
                        acts["other"] = acts.pop("other")
                        save_acts(srv.cache, acts)
                        return self.send(200, {"ok": True, "name": name})
                except (KeyError, OSError, ValueError) as e:
                    return self.send(400, {"error": str(e)})
                self.send(404, {"error": "not found"})

        class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        self.httpd = Server(("127.0.0.1", port), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


def open_review(cache, training_dir, wait_for_enter=True):
    import webbrowser
    with ReviewServer(cache, training_dir) as rs:
        print(f"\n  Review page: {rs.url}")
        try:
            webbrowser.open(rs.url)
        except Exception:  # noqa: BLE001
            pass
        print("  (If it didn't open, copy that address into your browser.)")
        print("  Click a row to jump to that moment, fix the act, and press Save. Saved corrections apply at once.")
        if wait_for_enter:
            ask("  Press Enter here when you're done reviewing", "")
        else:
            print("  Press Ctrl+C here to close it.")
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass


# ----------------------------------------------------------------- guided mode
SERVERS = [("LM Studio", "http://localhost:1234/v1"), ("Ollama", "http://localhost:11434/v1"),
           ("llama.cpp", "http://localhost:8080/v1"), ("KoboldCpp", "http://localhost:5001/v1")]


def list_models(url, api_key="", opener=None):
    req = urllib.request.Request(url.rstrip("/") + "/models",
                                 headers={"Authorization": f"Bearer {api_key}"} if api_key else {})
    with (opener or urllib.request.urlopen)(req, timeout=3) as r:
        return [m.get("id") for m in json.load(r).get("data", []) if m.get("id")]


def ask(prompt, default=""):
    try:
        v = input(f"{prompt}{f' [{default}]' if default else ''}: ").strip().strip('"')
    except EOFError:
        v = ""
    return v or default


def run_analyze(args, inputs, pairs=None, base=None):
    """Analyse every video. Returns how many finished, or None if you stopped it (progress is saved).
    `pairs` is a list of (video, script) already worked out (guided mode, which searches every sub-folder); `base` is
    the folder they are shown relative to."""
    vids = []
    if pairs is not None:
        vids = [v for v, _ in pairs]
        found = dict(pairs)
    else:
        for p in inputs:
            if os.path.isdir(p):
                vids += sorted(f for f in glob.glob(os.path.join(glob.escape(p), "*")) if f.lower().endswith(VIDEO_EXT))
            else:
                vids.append(p)
    done = 0
    with STOP:
        if STOP._tty or STOP._win:
            print("  >> Press S at any time to stop. Everything so far is saved; run again to carry on. <<\n")
        try:
            for i, v in enumerate(vids, 1):
                if pairs is not None:
                    s = found[v]
                    shown = os.path.relpath(v, base) if base else os.path.basename(v)
                    print(f"[{i}/{len(vids)}] {shown}  +  {os.path.basename(s)}")
                else:
                    s = args.script if getattr(args, "script", None) and len(vids) == 1 else find_script(v)
                    if not s:
                        print(f"- {os.path.basename(v)}: no matching .funscript (needs the same name), skipping")
                        continue
                    print(f"- {os.path.basename(v)}  +  {os.path.basename(s)}")
                if analyze(args, v, s):
                    done += 1
        except StopRequested:
            print("  Training stopped and saved. Run the trainer again to continue where it stopped.")
            return None
    return done


def ask_yes(prompt, default="n"):
    return ask(f"{prompt} (y/n)", default).lower().startswith("y")


DETAIL = [(10.0, "Normal", "10-second slices: fastest; brief moments blend into what's around them"),
          (5.0, "Detailed", "5-second slices: catches short moments like a gag at the base; about 2x longer"),
          (3.0, "Very detailed", "3-second slices: the finest; about 3x longer")]


def describe_prompt(name, current=""):
    print(f"\n  Describe '{name}' so the vision model knows what does and doesn't count. Say what you see")
    print("  (who does what, which body parts, at the tip or the base, pauses) and how it differs from")
    print("  similar acts. Example: \"Holds it all the way down at the base for a few seconds, may pull off")
    print("  coughing. Not regular deepthroat strokes.\"")
    if current:
        print(f"  Now: {current}")


def acts_step(cache):
    """Optional: add your own acts (with descriptions), answer questions about acts that need a better
    description, and choose how fine the analysis is. Returns the slice length in seconds."""
    print("\nStep 3/5  Acts and detail")
    acts, settings = load_acts(cache)
    mine = [n for n, a in acts.items() if not a["builtin"]]
    print("  Acts the trainer labels: " + ", ".join(n for n in acts if n != "other"))
    if mine:
        print(f"  (yours: {', '.join(mine)})")
    if ask_yes("  Add any acts of your own?", "n"):
        print("  One at a time; press Enter on an empty name when you're done.")
        while True:
            name = act_name(ask("\n  New act name (e.g. gag_hold, head_licking)", ""))
            if not name:
                break
            if name in acts:
                print(f"  '{name}' is already in the list.")
                continue
            if name in IGNORE_DEFAULT:
                print(f"  '{name}' is reserved, pick another name.")
                continue
            describe_prompt(name)
            desc = ask("  Description", "")
            acts[name] = {"description": desc, "builtin": False, "added": time.strftime("%Y-%m-%d"), "from": "you"}
            acts["other"] = acts.pop("other")
            save_acts(cache, acts)
            print(f"  Added '{name}'." + ("" if desc else " (No description yet: you'll be asked again next time.)"))

    flags = act_health(cache, acts)
    if flags:
        print("\n  Some acts would benefit from a better description:")
        for n, why in flags.items():
            print(f"    - {n}: {'; '.join(why)}")
        if ask_yes("  Go through them now?", "y"):
            for n, why in flags.items():
                describe_prompt(n, acts[n]["description"])
                print(f"  ({'; '.join(why)})")
                extra = ask("  Add detail (Enter to keep as is)", "")
                if extra:
                    acts[n]["description"] = (acts[n]["description"].rstrip(". ") + ". " + extra).strip(". ") + "." \
                        if acts[n]["description"].strip() else extra
                    save_acts(cache, acts)
                    print("  Saved.")
        print(f"  (To rewrite a description completely, edit {acts_path(cache)})")

    last = float(settings.get("window", 5.0))
    print("\n  How fine should the analysis be?")
    for i, (w, name, text) in enumerate(DETAIL, 1):
        print(f"    {i}. {name}: {text}" + ("   <- last time" if w == last else ""))
    default = str(next((i for i, (w, _, _) in enumerate(DETAIL, 1) if w == last), 1))
    c = ask("  Choose", default)
    window = DETAIL[int(c) - 1][0] if c.isdigit() and 1 <= int(c) <= len(DETAIL) else last
    save_acts(cache, load_acts(cache)[0], {"window": window})
    return window


def normalize_vlm_url(u):
    """What you typed -> the server's /v1 address: adds http:// and /v1 when they were left off."""
    u = u.strip().strip('"').rstrip("/")
    if not u.lower().startswith(("http://", "https://")):
        u = "http://" + u
    return u if u.endswith("/v1") else u + "/v1"


def ask_secret(prompt):
    """Ask without showing what is typed (falls back to a normal question where that is not possible)."""
    try:
        import getpass
        return getpass.getpass(f"{prompt}: ").strip().strip('"')
    except Exception:  # noqa: BLE001
        return ask(prompt, "")


def unlock_server(url, api_key=""):
    """The server answered 401/403: ask for its API key (up to 3 tries). Returns (url, models, key), or (None, [], key)."""
    print("  In LM Studio this is under Developer > Server Settings (the API key / authentication setting).")
    print("  Tip: to skip this question next time, set the VLM_API_KEY variable before starting the trainer.")
    for _ in range(3):
        key = ask_secret("  API key (press Enter to skip the vision model)")
        if not key:
            return None, [], api_key
        try:
            return url, list_models(url, key), key
        except urllib.error.HTTPError as e:
            print(f"  ! That key was not accepted ({e}). Check it and try again." if e.code in (401, 403) else f"  ! Couldn't use {url}: {e}")
        except Exception as e:  # noqa: BLE001
            print(f"  ! Couldn't reach {url}: {e}")
            break
    return None, [], api_key


def wizard(recheck=False, hybrid=False, device="cpu"):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    print("=" * 64)
    print(" Handy Adaptive trainer: guided mode")
    if hybrid:
        print("  Hybrid mode: local frame classifier + vision model + script analysis")
    if recheck:
        print("  Recheck mode: revisit finished pairs, including gaps in partial labels. Manual labels win.")
        print("  Choose a small test folder first. You can stop with S and resume with Recheck.")
    print(" (advanced users: run  python trainer.py --help  for options)")
    print("=" * 64)

    if not shutil.which(ffmpeg_path()):
        print("\n! ffmpeg was not found. Install it first:")
        print("    Windows:  winget install Gyan.FFmpeg   (then open a NEW window)")
        print("    macOS:    brew install ffmpeg")
        print("    Linux:    sudo apt install ffmpeg")
        return

    # 1. training folder: one folder, every sub-folder is searched; a script may be in a different folder from its video
    default_dir = os.path.join(root, "training")
    cache = os.path.join(root, "handy_cache")
    print("\nStep 1/5  Folder with your videos and scripts")
    print("  Give the top folder. Every folder inside it is searched, and a video's script may be in a")
    print("  different folder from the video. They need the SAME name, e.g. scene01.mp4 + scene01.funscript.")
    while True:
        folder = os.path.abspath(ask("  Folder", default_dir))
        try:
            folder = check_folder(normalize_folder(folder))
        except ValueError as exc:
            if (folder == default_dir and isinstance(exc.__cause__, FileNotFoundError)
                    and ask(f"  {folder} doesn't exist. Create it? (y/n)", "y").lower().startswith("y")):
                os.makedirs(folder)
                print(f"  Created. Copy your videos + funscripts into it, then run this again.")
                return
            print(f"  {exc}")
            continue
        print("  Searching...", flush=True)
        pairs, unpaired, folders, unreadable = scan_pairs([folder])
        total = len(pairs) + len(unpaired)
        if unreadable:
            print(f"  ! {len(unreadable)} folder(s) could not be read (permissions?), e.g. {unreadable[0]}")
        if not total:
            print(f"  No videos ({', '.join(e.lstrip('.') for e in VIDEO_EXT)}) found in {folder} or the folders inside it. Try another folder.")
            continue
        index = trained_index(cache)
        todo, trained_already, bad, seen = [], 0, 0, set()
        for v, sc in pairs:
            state_, fp = pair_status(argparse.Namespace(cache=cache), v, sc, index)
            if state_ == "bad":
                bad += 1
            elif fp in seen:                    # a copy of a script already counted (same motion)
                continue
            else:
                seen.add(fp)
                if state_ == "done" and not recheck:
                    trained_already += 1
                else:
                    todo.append((v, sc))
        # a script that runs far past the end of its video is for another video (or a longer cut): leave it out.
        # Only the ones still to train are checked (it reads each video's length, which is slow over a network).
        if todo:
            print(f"  Checking {len(todo)} script(s) against their video lengths...", flush=True)
        keep, dropped = [], set()
        for v, sc in todo:
            over = script_overrun(v, sc)
            if over:
                unpaired.append((v, f"its script ({sc}) runs {over / 60:.1f} min past the end of the video"))
                dropped.add((v, sc))
            else:
                keep.append((v, sc))
        todo = keep
        pairs = [pr for pr in pairs if pr not in dropped]
        print(f"  Found {total} video(s) in {folders} folder(s): {len(pairs)} with a script"
              + (f", {len(unpaired)} left out" if unpaired else "") + (f", {bad} with an unusable script" if bad else "") + ".")
        if len(todo) + trained_already <= 12:
            for v, sc in pairs:
                print(f"    {os.path.relpath(v, folder)}  +  {os.path.relpath(sc, folder)}")
        if unpaired:
            os.makedirs(cache, exist_ok=True)
            report_path = os.path.join(cache, "unpaired.txt")
            with open(report_path, "w", encoding="utf-8") as f:
                f.write("Videos that were not used because no script clearly belongs to them. Put the .funscript in the same "
                        "folder as the video (or a parallel folder with the same name) and give it the same name.\n\n"
                        + "\n".join(f"{v}\n    {why}" for v, why in unpaired) + "\n")
            for v, why in unpaired[:5]:
                print(f"    -- left out: {os.path.relpath(v, folder)} ({why.split(': ')[0]})")
            if len(unpaired) > 5:
                print(f"    ... and {len(unpaired) - 5} more")
            print(f"  The full list, with the reasons, is in {report_path}")
        if trained_already:
            print(f"  {trained_already} already trained (skipped), {len(todo)} to train.")
        if pairs:
            break
        print("  No usable pairs. Check the names match, then try again.")

    # 2. model server
    print("\nStep 2/5  Vision model")
    url, models = None, []
    api_key = os.environ.get("VLM_API_KEY", "")
    locked = None
    servers = ([("your server", os.environ["VLM_URL"])] if os.environ.get("VLM_URL") else []) + SERVERS
    for name, u in servers:
        try:
            models = list_models(u, api_key)
            url = u
            print(f"  Found {name} at {u}")
            break
        except urllib.error.HTTPError as e:
            if e.code in (401, 403) and not locked:
                locked = (name, u)
        except Exception:  # noqa: BLE001
            continue
    if not url and locked:
        print(f"  Found {locked[0]} at {locked[1]}, but it wants an API key.")
        url, models, api_key = unlock_server(locked[1], api_key)
    if not url:
        print("  No model server found. In LM Studio: open the Developer tab (green >_ icon),")
        print("  load your vision model, and switch the server Status to Running.")
        while True:
            u = ask("  Server URL (or press Enter to skip the vision model and use only your own labels)", "")
            if not u:
                break
            u = normalize_vlm_url(u)
            try:
                models = list_models(u, api_key)
                url = u
                break
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    print(f"  {u} wants an API key.")
                    url, models, api_key = unlock_server(u, api_key)
                    if url:
                        break
                else:
                    print(f"  ! Couldn't use {u}: {e}")
            except Exception as e:  # noqa: BLE001
                print(f"  ! Couldn't reach {u}: {e}")
            print("  Check the address (LM Studio shows it on the Developer tab) and try again.")
    model = ""
    if url:
        models = [m for m in models if "embed" not in m.lower()]
        if not models:
            print("  The server has no models available. Load your vision model and run this again.")
            return
        print("  Models:")
        for i, m in enumerate(models, 1):
            print(f"    {i}. {m}")
        while not model:
            c = ask("  Pick your VISION model (number)", "1" if len(models) == 1 else "")
            if c.isdigit() and 1 <= int(c) <= len(models):
                model = models[int(c) - 1]
        print(f"  Using {model}")

    if (recheck or hybrid) and not url:
        print("Recheck and hybrid modes need a vision server. No training changed.")
        return
    # 3. acts and detail
    if hybrid:
        print("  Hybrid mode: choose 3 (3 seconds) for short depth changes or position switches.")
    window = acts_step(cache)

    # 4. analyze
    args = argparse.Namespace(
        script=None, labels_csv=None, labels=None, window=window, frames=4, width=640, vlm_notes=False, recheck=recheck,
        cache=cache, vlm_url=url or "", model=model, api_key=api_key if url else "", timeout=300,
        hybrid=hybrid, device=device)
    if url:
        print("  Testing that the model accepts images...", end="", flush=True)
        err = self_test(args)
        if err:
            print(" problem")
            report(err)
            return
        print(" OK")

    print("\nStep 4/5  Analyzing")
    print(f"  This asks the model about every {window:g} s of video, so it can take a while.")
    if todo:
        load_specialist(args)
        result = run_analyze(args, [folder], pairs=todo, base=folder)
    else:
        print("  Everything in this folder is already trained.")
        result = trained_already
    if result is None:
        return
    if not result:
        print("\nNothing was analyzed. If you skipped the vision model, every video needs a")
        print("<video>.labels.csv first (see docs/USER_GUIDE.md, Part 10).")
        return
    print("\n" + "-" * 64)
    print("  Next: check the labels. The review page plays each video next to its labels: click a row")
    print("  to jump there, fix the act, Save. Rows marked 'model unsure' or 'unusual' are worth a look.")
    print("-" * 64)
    reviewed = False
    if ask_yes("\n  Open the review page now?", "y"):
        open_review(cache, folder)
        reviewed = True
    if not ask_yes("\nBuild the motion library now?", "y" if reviewed else "n"):
        print("\nOK. Run this again when you're ready (or: python trainer.py review).")
        return

    # 4. build
    print("\nStep 5/5  Building")
    trained = len(glob.glob(os.path.join(glob.escape(cache), "*.analysis.json")))
    print(f"  From everything trained so far: {trained} video(s) saved in {cache}")
    print("  (videos you've already deleted are included; keep this folder and back it up)")
    taste = next((p for p in (os.path.join(root, "handy-profile.json"), os.path.join(folder, "handy-profile.json"))
                  if os.path.exists(p)), None)
    if not taste:
        print("  Tip: export your taste in the extension (Learned taste > Export) and save handy-profile.json in")
        print(f"  {root} so phrases you liked are always kept.")
    out = os.path.join(root, "motion_library.json")
    build(argparse.Namespace(analyses=[cache], out=out, min_confidence=0.5, max_motifs=60, ignore=None, taste=taste,
                             summary_url="", summary_model="", model=model, api_key="", timeout=300))
    print(f"\nDone! Open Handy Adaptive in Marinara or SillyTavern and choose")
    print(f"Import motion_library.json:\n  {out}")
    print("\nOnce it feels right, you can delete the videos and scripts from the training folder: your training")
    print(f"and labels are kept in {cache}. (Labels can still be corrected later with: python trainer.py review)")


# ----------------------------------------------------------------- auto: a whole library, every folder
SKIP_DIRS = {"#recycle", "$recycle.bin", "lost+found", "system volume information"}


def windows_folder(value):
    """Accept Explorer paths and the forward slashes returned by Tk on Windows."""
    import ntpath
    path = value.strip().strip('"').replace("/", "\\")
    if path.startswith("\\\\"):
        # Keep the UNC prefix and make the share root explicit, even after '..'.
        prefix = "\\\\"
        if path[:8].lower() == "\\\\?\\unc\\":
            prefix = path[:8]
        elif path.startswith(("\\\\.\\", "\\\\?\\")):
            if not re.match(r"^\\\\\?\\[a-zA-Z]:\\", path):
                raise ValueError("Use a folder path such as Z:\\Videos or \\\\server\\share.")
            return ntpath.normpath(path)
        parts = [p for p in path[len(prefix):].split("\\") if p]
        if len(parts) < 2 or any(p in (".", "..") for p in parts[:2]):
            raise ValueError("Include both the server and share name, for example \\\\server\\share.")
        # Normalize the suffix independently. Windows strips the root separator
        # from extended UNC names if the entire path is passed to normpath.
        suffix = ntpath.normpath("\\" + "\\".join(parts[2:]))
        return prefix + "\\".join(parts[:2]) + suffix
    elif not re.match(r"^[a-zA-Z]:\\", path):
        raise ValueError("Use a full folder path such as Z:\\Videos or \\\\server\\share.")
    return ntpath.normpath(path)


def normalize_folder(value):
    if os.name == "nt":
        return windows_folder(value)
    path = value.strip().strip('"')
    if not os.path.isabs(path):
        raise ValueError("Choose a folder or paste its full path.")
    return os.path.normpath(path)


def folder_error(path, exc):
    code = getattr(exc, "winerror", None)
    if isinstance(exc, PermissionError) or code in (5, 65, 86, 1219, 1326, 1909):
        hint = ("Access denied. Open this folder in File Explorer with the same Windows account and sign in "
                "if prompted. Check that you can list and read files." if code or os.name == "nt"
                else "Access denied. Check folder read permissions.")
    elif isinstance(exc, NotADirectoryError) or code == 267:
        hint = "Select a folder instead of a file."
    elif path.startswith("\\\\") or code in (53, 64, 67, 121, 1231, 2250):
        hint = ("Windows could not open the network folder. Check the server and share names in File Explorer, "
                "then check the network connection and sign in if prompted.")
    elif os.name == "nt" and code in (2, 3, 15, 21):
        hint = ("Windows cannot find the folder. For a mapped drive, run the trainer as the same user as "
                "File Explorer or paste the full \\\\server\\share path.")
    else:
        hint = "Cannot read the folder. Check the path and permissions."
    return f"{hint} {exc}"


def check_folder(path):
    # Windows may refuse metadata queries on the root of an accessible SMB share.
    # Test the same directory listing used by os.walk. An empty listing is valid.
    try:
        with os.scandir(path) as entries:
            next(entries, None)
    except OSError as exc:
        raise ValueError(folder_error(path, exc)) from exc
    return path


def script_key(filename):
    """'Scene 1.funscript' and 'Scene 1.mp4.funscript' both belong to the video 'Scene 1' (capitals ignored)."""
    name = os.path.splitext(filename)[0]
    if name.lower().endswith(VIDEO_EXT):
        name = os.path.splitext(name)[0]
    return unicodedata.normalize("NFC", name).casefold()     # macOS shares store accents in the other Unicode form


def scan_pairs(roots, cancelled=None, progress=None, strict_root=False):
    """Find every video under `roots` (all sub-folders) and its script, by the same name.
    A video's script is the one in the same folder, or in a parallel folder with the same name (Videos/Creator and
    Scripts/Creator), or the only one with that name anywhere. When that isn't clear, the video is left out rather
    than risk teaching the wrong motion: a script is never given to two videos in different folders.
    Returns (pairs, unpaired, folders, unreadable); `unpaired` is a list of (video, why)."""
    videos, scripts, seen_dirs, seen_files, folders, unreadable = [], {}, set(), set(), 0, []
    for root in roots:
        def record_error(exc):
            if strict_root and exc.filename == root:
                raise ValueError(folder_error(root, exc)) from exc
            unreadable.append(exc.filename)

        for dirpath, dirs, files in os.walk(root, followlinks=True, onerror=record_error):
            if cancelled and cancelled():
                raise StopRequested()
            real = os.path.realpath(dirpath)
            if real in seen_dirs:               # a link back into a folder already searched
                dirs[:] = []
                continue
            seen_dirs.add(real)
            folders += 1
            dirs[:] = sorted(d for d in dirs if not d.startswith((".", "@")) and d.lower() not in SKIP_DIRS)
            if progress and (folders == 1 or folders % 25 == 0):
                progress(f"Scanning folders ({folders} visited). Found {len(videos)} videos so far...")
            for i, fn in enumerate(sorted(files)):
                if cancelled and i % 100 == 0 and cancelled():
                    raise StopRequested()
                low = fn.lower()
                if fn.startswith(".") or not low.endswith(VIDEO_EXT + (".funscript",)):
                    continue
                path = os.path.join(dirpath, fn)
                canonical = os.path.realpath(path)
                if canonical in seen_files:
                    continue
                seen_files.add(canonical)
                if low.endswith(VIDEO_EXT):
                    videos.append(path)
                else:
                    scripts.setdefault(script_key(fn), []).append(path)

    def parts(path):
        return [unicodedata.normalize("NFC", x).casefold() for x in os.path.dirname(path).split(os.sep) if x]

    def match(video, script):
        """How many folder names match, counting from the file's own folder outwards (same folder = all of them)."""
        a, b, n = parts(video), parts(script), 0
        while n < min(len(a), len(b)) and a[-1 - n] == b[-1 - n]:
            n += 1
        return n

    choice, unpaired = {}, []
    for v in videos:
        cands = scripts.get(script_key(os.path.basename(v)), [])
        if not cands:
            unpaired.append((v, "no script with this name"))
        elif len(cands) == 1:
            choice[v] = (cands[0], match(v, cands[0]))
        else:
            ranked = sorted(cands, key=lambda c: match(v, c), reverse=True)
            top = match(v, ranked[0])
            if top >= 1 and match(v, ranked[1]) < top:
                choice[v] = (ranked[0], top)
            else:
                unpaired.append((v, "several scripts with this name and none clearly belongs to it: " + "; ".join(ranked[:3])))
    claims = {}
    for v, (sc, m) in choice.items():
        claims.setdefault(sc, []).append((m, v))
    pairs = []
    for sc, vs in claims.items():
        best = max(m for m, _ in vs)
        top = [v for m, v in vs if m == best]
        # one script, several videos: fine if they sit in one folder (the same scene in two formats); otherwise
        # it's only safe when one of them clearly matches the script's folder better than the others
        keep = top if len({os.path.dirname(v) for v in top}) == 1 else []
        for m, v in vs:
            if v in keep:
                pairs.append((v, sc))
            else:
                unpaired.append((v, "its script is also the match for other videos: " + sc))
    pairs.sort(key=lambda x: x[0])
    return pairs, unpaired, folders, unreadable


def _tool_text(cmd):
    """Run ffprobe/ffmpeg and return (stdout, stderr) as text. Decoded as UTF-8 and never strict: on Windows the
    default is cp1252, and a file name or tag with an unusual character made reading the output fail."""
    r = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
    return r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")


def video_seconds(path):
    """Length of a video in seconds, or None if it can't be read. Uses ffprobe; if only ffmpeg is installed
    (some builds ship without ffprobe) it reads the "Duration:" line ffmpeg prints."""
    try:
        if shutil.which("ffprobe"):
            out = _tool_text(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path])[0].strip()
            try:
                if out:
                    return float(out)
            except ValueError:                  # ffprobe printed something else: read ffmpeg's Duration line instead
                pass
        err = _tool_text([ffmpeg_path(), "-hide_banner", "-i", path])[1]
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else None
    except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
        return None


def script_overrun(video, script, slack=30.0):
    """If the script runs well past the end of the video it can't be this video's script: how many seconds past, else 0."""
    try:
        pts = load_funscript(script)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return 0
    length = video_seconds(video)
    if not pts or length is None:
        return 0
    over = pts[-1][0] / 1000.0 - length
    return over if over > slack else 0


class ModelRefusing(Exception):
    """Several videos in a row got no usable answers from the vision model."""


def unusable_window(w):
    # A valid abstention is reviewable. Only broken replies and failed reads count as failures.
    return (w.get("vlm") or {}).get("invalid", w.get("confidence", 0) == 0 and w.get("act") in IGNORE_DEFAULT)


def unusable_answers(path):
    """(slices asked of the model, slices with no usable answer, the analysis) for a saved analysis. A refusal or
    malformed reply counts as a failure. Valid uncertainty goes to review."""
    with open(path, encoding="utf-8") as f:
        a = json.load(f)
    asked = bad = 0
    for w in a.get("windows", []):
        if w.get("source") not in ("vlm", "none"):          # idle stretches and your own labels weren't asked
            continue
        asked += 1
        bad += unusable_window(w)
    return asked, bad, a


def reject_analysis(path, a):
    """Un-train a video whose answers were unusable: forget those answers (so they are asked again) and mark it
    unfinished, so it isn't counted as trained or built into the library."""
    for w in a["windows"]:
        if w.get("source") in ("vlm", "none") and unusable_window(w):
            w["vlm"] = None
    a["complete"] = False
    write_json(path, a, indent=1)


def trained_index(cache):
    """{script fingerprint: (analysis path, finished?)} for everything trained so far, whatever the video is called now."""
    idx = {}
    for path in sorted(glob.glob(os.path.join(glob.escape(cache), "*.analysis.json"))):
        try:
            with open(path, encoding="utf-8") as f:
                a = json.load(f)
            fp, complete = stored_fingerprint(a), bool(a.get("complete", True))   # saved before the flag existed = finished
        except (OSError, ValueError, AttributeError):
            continue
        if fp not in idx or (complete and not idx[fp][1]):
            idx[fp] = (path, complete)
    return idx


def pair_status(args, video, script, index):
    """('done' | 'resume' | 'new' | 'bad', fingerprint) for one pair, without analysing anything.
    done = already trained (finished); resume = stopped part-way; new = never trained; bad = unusable script.
    A finished one is trained again only if you've saved a newer labels CSV for it since."""
    try:
        pts = load_funscript(script)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "bad", None
    if len(pts) < 4:
        return "bad", None
    fp = fingerprint(extrema(pts))
    if fp not in index:                         # recognised by what the script does, not by file name or folder
        return "new", fp
    path, complete = index[fp]
    if not complete:
        return "resume", fp
    labels = [os.path.splitext(video)[0] + ".labels.csv",
              os.path.join(args.cache, os.path.basename(path)[: -len(".analysis.json")] + ".labels.csv")]
    if any(os.path.exists(x) and os.path.getmtime(x) > os.path.getmtime(path) for x in labels):
        return "resume", fp                     # you corrected its labels: apply them (no new model questions)
    return "done", fp


def find_taste(args):
    for p in (args.taste, os.path.join(os.path.dirname(os.path.abspath(args.cache)), "handy-profile.json"),
              os.path.join(ROOT, "handy-profile.json")):
        if p and os.path.exists(p):
            return p
    return None


def auto_pass(args, roots):
    """One scan + training pass. Returns the number of videos trained; raises SystemExit(1) if the model fails."""
    ctl = getattr(args, "ctl", None)
    if ctl:
        ctl.update(state="scanning", message="Searching the folders...", current="", index=0, total=0)
    print(f"Searching {', '.join(roots)} ...", flush=True)
    pairs, unpaired, folders, unreadable = scan_pairs(roots)
    total = len(pairs) + len(unpaired)
    todo, done, bad, dup, seen, index = [], 0, 0, 0, set(), trained_index(args.cache)
    for v, s in pairs:
        state, fp = pair_status(args, v, s, index)
        if state == "bad":
            bad += 1
        elif fp in seen:                        # a copy of a script already counted (same motion)
            dup += 1
        else:
            seen.add(fp)
            if state == "done" and not getattr(args, "recheck", False):
                done += 1
            else:
                todo.append((v, s))
    # a script that runs far past the end of the video belongs to a different video (or a longer cut): don't train on it
    keep, too_long = [], 0
    for v, s in todo:
        over = script_overrun(v, s)
        if over:
            too_long += 1
            unpaired.append((v, f"its script ({s}) runs {over / 60:.1f} min past the end of the video"))
        else:
            keep.append((v, s))
    todo = keep
    os.makedirs(args.cache, exist_ok=True)
    report_path = os.path.join(args.cache, "unpaired.txt")
    if unpaired:
        with open(report_path, "w", encoding="utf-8") as f:
            f.write("Videos that were not trained because no script clearly belongs to them. Put the .funscript in the same "
                    "folder as the video (or a parallel folder with the same name) and give it the same name.\n\n" + "\n".join(f"{v}\n    {why}" for v, why in unpaired) + "\n")
    elif os.path.exists(report_path):
        os.remove(report_path)
    if unreadable:
        print(f"  ! {len(unreadable)} folder(s) could not be read (permissions?), e.g. {unreadable[0]}", flush=True)
    print(f"Found {total} video(s) in {folders} folder(s): {len(pairs) - too_long} with a script"
          + (f", {len(unpaired)} left out because no script clearly belongs to them (listed in {report_path})" if unpaired else "")
          + (f", {bad} with an unusable script" if bad else "") + ".")
    print(f"  {done} already trained (skipped)" + (f", {dup} duplicate(s) of those" if dup else "")
          + f", {len(todo)} to train.", flush=True)
    if args.limit and len(todo) > args.limit:
        print(f"  Training {args.limit} this time (--limit); the rest next run.")
        todo = todo[: args.limit]
    trained, failed, refused, in_a_row, started = 0, 0, 0, 0, time.time()
    if ctl:
        ctl.update(state="training", message=f"{done} already trained, {len(todo)} to train", total=len(todo), index=0,
                   trained=0, already=done)
    for i, (v, s) in enumerate(todo, 1):
        if ctl and ctl.paused:
            raise StopRequested()
        t0 = time.time()
        print(f"[{i}/{len(todo)}] {os.path.basename(v)}", flush=True)
        if ctl:
            ctl.update(index=i, current=os.path.basename(v))
        buf = io.StringIO()
        try:
            with (contextlib.nullcontext() if args.verbose else contextlib.redirect_stdout(buf)):
                ok = analyze(args, v, s)
        except SystemExit:
            sys.stdout.write("\nThe vision model had a problem (see above). Training stopped; what's done is saved.\n")
            raise SystemExit(1) from None
        except StopRequested:
            raise
        except Exception as e:  # noqa: BLE001 - one bad file must not stop the other hundreds
            failed += 1
            print(f"    failed: {type(e).__name__}: {str(e)[:160]}", flush=True)
            continue
        if not ok:
            failed += 1
            print("    skipped: could not be analysed", flush=True)
            continue
        asked, bad, saved = unusable_answers(ok)
        if asked >= 3 and bad * 2 >= asked:         # the model gave nothing usable for at least half the slices
            reject_analysis(ok, saved)
            refused += 1
            in_a_row += 1
            print(f"    warning: no usable answer from the model for {bad} of {asked} slices (is it refusing?). "
                  "Not counted as trained; it will be asked again next run.", flush=True)
            limit = getattr(args, "unusable_limit", 3)
            if limit and in_a_row >= limit:
                raise ModelRefusing(f"Unusable replies on at least half of the intervals in {limit} consecutive video(s). The model may be refusing "
                                    "the images (some models do with explicit content) or can't see them. Try another vision "
                                    "model or a less filtered variant (see TRAINING.md), then start again: these videos will be asked again.")
            continue
        in_a_row = 0
        trained += 1
        if ctl:
            ctl.update(trained=trained)
        line = next((l.strip() for l in buf.getvalue().splitlines() if l.strip().startswith("labelled time:")), "")
        print(f"    done in {fmt_time(time.time() - t0)}" + (f"  ({line[len('labelled time: '):][:90]})" if line else ""),
              flush=True)
    if todo:
        print(f"Trained {trained} video(s) in {fmt_time(time.time() - started)}" + (f"; {failed} could not be analysed" if failed else "")
              + (f"; {refused} got no usable answers from the model and will be redone" if refused else "") + ".")
    out = args.out
    if not args.no_build and (trained or not os.path.exists(out)) and any(d for _, d in trained_index(args.cache).values()):
        print("\nBuilding the motion library from everything trained so far ...", flush=True)
        build_finished(args)
        print(f"\nLibrary saved to {out}. Import it in Handy Adaptive (Import motion_library.json).")
    elif not trained:
        print("Nothing new to train.")
    return trained


def build_finished(args):
    """Build the library from videos whose training is finished (never from a half-done one)."""
    build(argparse.Namespace(analyses=[args.cache], out=args.out, min_confidence=0.5, max_motifs=args.max_motifs,
                             ignore=None, taste=find_taste(args), summary_url="", summary_model="", model=args.model,
                             api_key=args.api_key, timeout=args.timeout, complete_only=True, consensus=getattr(args, "consensus", False)))


def exports_dir(args):
    return os.path.join(os.path.dirname(os.path.abspath(args.out)), "exports")


def list_exports(args):
    return sorted((os.path.basename(p) for p in glob.glob(os.path.join(glob.escape(exports_dir(args)), "motion_library-*.json"))),
                  reverse=True)


def save_and_export(args, keep=10):
    """Write the library from the finished videos, then keep a dated copy in exports/. Returns the copy's path,
    or None if no video is finished yet."""
    if not any(done for _, done in trained_index(args.cache).values()):
        return None
    with contextlib.redirect_stdout(io.StringIO()):
        build_finished(args)
    os.makedirs(exports_dir(args), exist_ok=True)
    copy = os.path.join(exports_dir(args), time.strftime("motion_library-%Y%m%d-%H%M%S.json"))
    shutil.copyfile(args.out, copy + ".part")       # never leave a half-written copy in the list
    os.replace(copy + ".part", copy)
    for old in list_exports(args)[keep:]:
        with contextlib.suppress(OSError):
            os.remove(os.path.join(exports_dir(args), old))
    return copy


CONTROL_PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Handy trainer</title>
<style>
body{font:16px system-ui,sans-serif;max-width:34rem;margin:2rem auto;padding:0 1rem;background:#15171c;color:#e8e8ec}
h1{font-size:1.2rem;margin:0 0 1rem}.card{background:#20232b;border-radius:10px;padding:1rem;margin:0 0 1rem}
#state{font-size:1.4rem;font-weight:600}.sub{color:#9aa0ad;margin-top:.3rem;overflow-wrap:anywhere}
button{font:inherit;padding:.7rem 1.4rem;border:0;border-radius:8px;margin-right:.5rem;cursor:pointer;color:#fff}
#pause{background:#c0502d}#resume{background:#2f8f5b}button:disabled{opacity:.35;cursor:default}
a{color:#7fb2ff}ul{padding-left:1.2rem;margin:.4rem 0}progress{width:100%;height:.8rem;accent-color:#2f8f5b;margin-top:.6rem}
</style>
<h1>Handy Adaptive trainer</h1>
<div class=card><div id=state>...</div><div class=sub id=msg></div><div class=sub id=cur></div>
<progress id=bar max=1 value=0 hidden></progress></div>
<div class=card><button id=pause>Pause and save</button><button id=resume>Resume</button>
<div class=sub>Pause stops now, saves the videos that are finished (not a half-done one), and keeps a dated copy of
the library below. Resume carries on where it stopped, even after the server restarts.</div></div>
<div class=card><b>Library</b><ul id=files></ul><div class=sub><a href=/download/latest>Latest motion_library.json</a></div></div>
<script>
const $=i=>document.getElementById(i);
const names={starting:"Starting",scanning:"Looking for videos",training:"Training",pausing:"Pausing, saving...",paused:"Paused",
finished:"Finished",waiting:"Waiting for new files",error:"Problem"};
async function go(path){await fetch(path,{method:"POST"});refresh()}
$("pause").onclick=()=>go("/pause");$("resume").onclick=()=>go("/resume");
async function refresh(){try{const s=await (await fetch("/status")).json();
$("state").textContent=names[s.state]||s.state;$("msg").textContent=s.message||"";
$("cur").textContent=s.current?("Now: "+s.current+" ("+s.index+" of "+s.total+")"):"";
$("bar").hidden=!(s.total>0&&["training","pausing"].includes(s.state));$("bar").value=s.total?Math.max(0,s.index-1)/s.total:0;
$("pause").disabled=s.paused||["finished","error"].includes(s.state);$("resume").disabled=!s.paused;
$("files").innerHTML=s.exports.length?s.exports.map(n=>'<li><a href="/download/'+n+'">'+n+'</a></li>').join(""):"<li>none yet</li>";
}catch(e){$("state").textContent="Not reachable"}}
refresh();setInterval(refresh,3000);
</script>"""


class Control:
    """Pause / Resume for a long run. `paused` is kept in a small file, so a restarted container (or server) stays
    paused until you press Resume, and a run that was never paused simply carries on."""

    def __init__(self, state_path):
        self.path, self.lock = state_path, threading.Lock()
        self.paused, self.exported = False, ""
        self.status = {"state": "starting", "message": "", "current": "", "index": 0, "total": 0, "trained": 0}
        try:
            with open(state_path, encoding="utf-8") as f:
                d = json.load(f)
            self.paused, self.exported = bool(d.get("paused")), d.get("exported", "")
        except (OSError, ValueError, AttributeError):
            pass

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        write_json(self.path, {"paused": self.paused, "exported": self.exported, "changed": time.strftime("%Y-%m-%d %H:%M:%S")})

    def update(self, **kw):
        with self.lock:
            self.status.update(kw)

    def snapshot(self, args):
        with self.lock:
            return {**self.status, "paused": self.paused, "exports": list_exports(args)}

    def pause(self):
        with self.lock:
            if self.paused:
                return
            self.paused, self.exported = True, ""
            if self.status["state"] in ("scanning", "training"):
                self.status.update(state="pausing", message="Stopping and saving what's finished...")
        self.save()
        STOP.requested = True                      # the vision-model wait and the slice loop both check this

    def resume(self):
        with self.lock:
            if not self.paused:
                return
            self.paused, self.exported = False, ""
            self.status.update(state="starting", message="Resuming...")
        self.save()

    def hold(self, args):
        """Paused: write the library from the finished videos once, then wait for Resume."""
        if not (self.exported and os.path.exists(self.exported)):
            self.update(state="pausing", message="Saving what's finished...")
            try:
                self.exported = save_and_export(args) or ""
            except SystemExit:
                self.exported = ""
            self.save()
        note = (f"Saved. Copy: {os.path.basename(self.exported)}" if self.exported else "Nothing finished yet, so no library to save.")
        self.update(state="paused", current="", message=note)
        print(f"Paused. {note}. Press Resume on the control page to carry on.", flush=True)
        while self.paused:
            time.sleep(0.5)
        print("Resuming.", flush=True)

    def wait(self, seconds):
        end = time.time() + seconds
        while time.time() < end and not self.paused:
            time.sleep(1)

    def serve(self, args, port):
        ctl = self

        class H(http.server.BaseHTTPRequestHandler):
            def send(self, body, ctype="application/json", code=200, extra=None):
                data = body if isinstance(body, bytes) else body.encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                path = urllib.parse.unquote(self.path.split("?")[0])
                if path in ("/", "/index.html"):
                    self.send(CONTROL_PAGE, "text/html; charset=utf-8")
                elif path == "/status":
                    self.send(json.dumps(ctl.snapshot(args)))
                elif path.startswith("/download/"):
                    name = os.path.basename(path[len("/download/"):])
                    file = args.out if name == "latest" else (os.path.join(exports_dir(args), name) if name in list_exports(args) else None)
                    if not file or not os.path.isfile(file):
                        return self.send('{"error":"not found"}', code=404)
                    with open(file, "rb") as f:
                        self.send(f.read(), "application/json", extra={
                            "Content-Disposition": 'attachment; filename="%s"' % ("motion_library.json" if name == "latest" else name)})
                else:
                    self.send('{"error":"not found"}', code=404)

            def do_POST(self):
                path = self.path.split("?")[0]
                if path == "/pause":
                    ctl.pause()
                elif path == "/resume":
                    ctl.resume()
                else:
                    return self.send('{"error":"not found"}', code=404)
                self.send(json.dumps(ctl.snapshot(args)))

            def log_message(self, *a):
                pass

        class Server(http.server.ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, *a):
                pass

        srv = Server(("0.0.0.0", port), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print(f"Control page (Pause / Resume): http://<this machine>:{port}/", flush=True)


TERMINATING = {"now": False}


def auto_main(args):
    try:
        roots = [check_folder(normalize_folder(os.path.abspath(r))) for r in args.inputs]
    except ValueError as exc:
        print(f"! {exc}", file=sys.stderr)
        return 1
    if not shutil.which(ffmpeg_path()):
        print("! ffmpeg was not found", file=sys.stderr)
        return 1
    args.script = args.labels_csv = args.labels = None
    args.vlm_notes = False

    ctl = args.ctl = Control(os.path.join(os.path.dirname(os.path.abspath(args.cache)), "control.json"))
    if args.port:
        ctl.serve(args, args.port)

    def term(*_):                               # `docker stop` / kill: save what's done and leave cleanly
        TERMINATING["now"] = True
        raise KeyboardInterrupt()
    signal.signal(signal.SIGTERM, term)
    while True:
        try:
            if ctl.paused:
                ctl.hold(args)
                continue
            ctl.update(state="starting", message="")
            if args.vlm_url:
                print(f"Checking the model server at {args.vlm_url} (model: {args.model})...", flush=True)
                err = self_test(args)
                if err:
                    report(err)
                    ctl.update(state="error", message=f"The vision model server can't be used: {err}")
                    if not args.watch:
                        return 1
                    print(f"Will try again in {args.watch:g} h.", flush=True)
                else:
                    print("  OK\n", flush=True)
                    with STOP:
                        auto_pass(args, roots)
            else:
                with STOP:
                    auto_pass(args, roots)
            if ctl.paused:
                continue
            if not args.watch:
                ctl.update(state="finished", message="All done.", current="")
                return 0
            ctl.update(state="waiting", message=f"Looking for new files again in {args.watch:g} h", current="")
            print(f"\nChecking again in {args.watch:g} h for new files. (Stop the container to end.)", flush=True)
            ctl.wait(args.watch * 3600)
        except ModelRefusing as e:
            print(f"\n! {e}", file=sys.stderr, flush=True)
            ctl.update(state="error", message=str(e))
            if not args.watch:
                return 1
            print(f"Will try again in {args.watch:g} h.", flush=True)
            ctl.wait(args.watch * 3600)
        except SystemExit as e:
            ctl.update(state="error", message="The vision model had a problem; see the log.")
            if not args.watch:
                return e.code if isinstance(e.code, int) else 1
            print(f"Will try again in {args.watch:g} h.", flush=True)
            ctl.wait(args.watch * 3600)
        except (StopRequested, KeyboardInterrupt):
            if ctl.paused and not TERMINATING["now"]:
                continue                        # a Pause: save, export, wait for Resume
            print("\nStopped. Everything so far is saved; start it again to carry on.", flush=True)
            return 0


# ----------------------------------------------------------------- cli
def adopt_old_cache():
    """Earlier versions saved command-line training in trainer/handy_cache: bring it into the shared folder."""
    old = os.path.join(ROOT, "trainer", "handy_cache")
    if not os.path.isdir(old):
        return
    moved = 0
    for f in os.listdir(old):
        if f.endswith((".analysis.json", ".review.csv")) and not os.path.exists(os.path.join(DEFAULT_CACHE, f)):
            os.makedirs(DEFAULT_CACHE, exist_ok=True)
            shutil.copy2(os.path.join(old, f), os.path.join(DEFAULT_CACHE, f))
            moved += f.endswith(".analysis.json")
    if moved:
        print(f"Copied {moved} earlier trained video(s) from {old} into {DEFAULT_CACHE} (the old folder is left as it was).")


def score_predictions(pairs):
    """One vote per tested window. Abstentions count as misses for recall."""
    total = len(pairs)
    attempted = sum(pred != "unknown" for _, pred in pairs)
    correct = sum(pred == actual for actual, pred in pairs)
    def ratio(a, b):
        return round(a / b, 4) if b else None
    result = {"windows": total, "coverage": ratio(attempted, total), "accuracy": ratio(correct, total),
              "accuracy_when_decided": ratio(correct, attempted), "by_label": {}, "confusions": {}}
    for label in sorted({x for pair in pairs for x in pair} - {"unknown"}):
        n = sum(y == label for y, _ in pairs)
        predicted = sum(p == label for _, p in pairs)
        tp = pairs.count((label, label))
        result["by_label"][label] = {"actual": n, "predicted": predicted, "false_positives": predicted - tp,
                                     "precision": ratio(tp, predicted), "recall": ratio(tp, n)}
    for actual, pred in pairs:
        if actual != pred:
            key = f"{actual} -> {pred}"
            result["confusions"][key] = result["confusions"].get(key, 0) + 1
    return result


def show_comparison(result):
    def pct(value):
        return "n/a" if value is None else f"{value:.0%}"
    prior = result["first_pass"]
    print("\nChecked windows           First pass       Hybrid")
    print(f"Accuracy                 {pct(prior['accuracy']):>10}   {pct(result['accuracy']):>10}")
    print(f"Coverage                 {pct(prior['coverage']):>10}   {pct(result['coverage']):>10}")
    print("\nLabel              Actual    Precision before / after     Recall before / after")
    for name in ("deepthroat", "blowjob", "cowgirl", "reverse_cowgirl", "doggy", "titjob"):
        a = prior["by_label"].get(name, {})
        b = result["by_label"].get(name, {})
        print(f"{name:18} {b.get('actual', 0):>6}       {pct(a.get('precision')):>6} / {pct(b.get('precision')):<6}"
              f"          {pct(a.get('recall')):>6} / {pct(b.get('recall')):<6}")
    print("n/a means there were no predictions or no checked examples for that measure.")
    for pair in ("blowjob -> deepthroat", "deepthroat -> blowjob", "cowgirl -> reverse_cowgirl",
                 "reverse_cowgirl -> cowgirl"):
        print(f"{pair} errors: {prior['confusions'].get(pair, 0)} before, {result['confusions'].get(pair, 0)} after")


def parent_score(pairs):
    """Separate contact-family correctness from strict label correctness."""
    import hybrid
    def parent(label):
        if label in hybrid.FAMILIES["bj"] or label == "oral_unspecified":
            return "oral_unspecified"
        if label in hybrid.POSES.values():
            return "intercourse"
        return label
    return score_predictions([(parent(actual), parent(pred)) for actual, pred in pairs])


def benchmark_video(data, folder, index):
    """Resolve a saved video for benchmarking, verifying identity across nested moves."""
    path, _ = resolve_media(data, folder, index)
    return path


def benchmark(args):
    """Fresh inference only. Never save predictions to the training cache or send the checked label."""
    args.acts, _ = load_acts(args.cache)
    args.hints = {}
    pool = {}
    index = {}
    checked = unavailable = 0
    unavailable_by_reason = {}
    for a in saved_analyses(args.cache):
        n = sum(w.get("source") == "manual" for w in a.get("windows", []))
        if not n:
            continue
        checked += n
        video, status = resolve_media(a, args.training, index)
        if not video:
            unavailable_by_reason[status] = unavailable_by_reason.get(status, 0) + n
            unavailable += n
            continue
        ext = stored_ext(a) if getattr(args, "hybrid", False) else []
        for w in a.get("windows", []):
            broad_target = getattr(args, "consensus", False) and w.get("act") == "oral_unspecified"
            if w.get("source") != "manual" or (w.get("act") not in args.acts and not broad_target) or not w.get("features"):
                continue
            if w["end"] - w["start"] < 0.6:
                continue
            pool.setdefault(w["act"], []).append((video, w, ext))
    details = " ".join(f"{n} {reason}. {MEDIA_ERRORS[reason]}" for reason,n in sorted(unavailable_by_reason.items()))
    if details:
        print(details)
    if not pool:
        sys.exit(f"No eligible benchmark intervals. {checked} checked, {unavailable} without accessible video. {details} "
                 "Select the exact folder containing the reviewed video or reconnect the share. "
                 "Use checked labels with motion and at least 0.6 seconds. Refinement can use cached features offline.")
    if not args.model:
        try:
            models = [m for m in list_models(args.vlm_url, args.api_key) if "embed" not in m.lower()]
        except urllib.error.HTTPError as err:
            if err.code not in (401, 403):
                sys.exit(str(err))
            _, models, args.api_key = unlock_server(args.vlm_url, args.api_key)
        except (OSError, ValueError) as err:
            sys.exit(f"Start the LM Studio server or specify --vlm-url and --model. {err}")
        if not models:
            sys.exit("Load a vision model first.")
        for i, name in enumerate(models, 1):
            print(f"  {i}. {name}")
        choice = ask("Vision model number", "1" if len(models) == 1 else "")
        if not choice.isdigit() or not 1 <= int(choice) <= len(models):
            sys.exit("Choose a listed model number.")
        args.model = models[int(choice) - 1]
    err = self_test(args)
    if err:
        report(err)
        sys.exit(1)
    load_specialist(args)
    sample = []
    for label, rows in sorted(pool.items()):
        random.Random(17).shuffle(rows)
        sample.extend(rows[:args.per_label])
    random.Random(42).shuffle(sample)
    identity = [(os.path.abspath(v), w["start"], w["end"], w["act"]) for v, w, _ in sample]
    sample_id = hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:12]
    print(f"Testing {len(sample)} checked windows on {args.model} (sample {sample_id})")
    pairs, baseline, errors = [], [], 0
    comparison, by_source, additions = [], {}, []
    consensus = getattr(args, "consensus", False)
    with STOP:
        try:
            for video, w, ext in sample:
                if STOP.check():
                    raise StopRequested()
                args.motion_points = motion_points(ext, w["start"], w["end"])
                result = query_window(args, video, w["start"], w["end"], w["features"], list(args.acts))
                if not result or result.get("invalid"):
                    errors += 1
                pred = result["act"] if result and result.get("confidence", 0) >= 0.5 else "unknown"
                pairs.append((w["act"], pred))
                if consensus:
                    # Reuse the same fresh first pass. The target is only used for scoring.
                    proposal = None
                    if pred == "unknown" and result:
                        blind = dict(start=w["start"], end=w["end"], source="vlm", act=pred,
                                     vlm=dict(result, vision_key="benchmark"))
                        check_consensus(args, video, blind)
                        proposal = consensus_decision(blind)
                    output = proposal[0] if proposal else pred
                    comparison.append((w["act"], output))
                    by_source.setdefault(video, []).append((w["act"], pred, output))
                    if proposal:
                        additions.append((w["act"], output))
                trace = (result or {}).get("hybrid", {})
                base = trace.get("primary", pred) if trace.get("primary_confidence", 1) >= .5 else "unknown"
                baseline.append((w["act"], base))
        except (KeyboardInterrupt, StopRequested):
            sys.exit("Benchmark stopped. No training data changed.")
    report_data = dict(model=args.model, sample=sample_id, failed_reads_or_replies=errors,
                       frames=args.frames, width=args.width, **score_predictions(pairs))
    if getattr(args, "specialist", None):
        report_data.update(specialist=args.specialist.version, first_pass=score_predictions(baseline))
    if consensus:
        report_data["consensus"] = score_predictions(comparison)
        report_data["added_only"] = score_predictions(additions)
        report_data["by_source"] = [
            dict(hybrid=score_predictions([(y, p) for y, p, _ in rows]),
                 consensus=score_predictions([(y, q) for y, _, q in rows]))
            for _, rows in sorted(by_source.items())]
        report_data["consensus_version"] = CONSENSUS_VERSION
        report_data["parent_scores"] = dict(hybrid=parent_score(pairs), consensus=parent_score(comparison),
                                             added_only=parent_score(additions))
    print(json.dumps(report_data, indent=2))
    if "first_pass" in report_data:
        show_comparison(report_data)
    if args.report:
        with open(args.report, "x", encoding="utf-8") as f:
            json.dump(report_data, f, indent=2)


def main():
    if sys.argv[1:2] != ["benchmark"]:
        adopt_old_cache()
    if len(sys.argv) == 1 or sys.argv[1:] == ["--recheck"] or sys.argv[1] == "guided":
        guided = argparse.ArgumentParser(description="Interactive trainer")
        guided.add_argument("--recheck", action="store_true")
        guided.add_argument("--hybrid", action="store_true")
        guided.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
        options = guided.parse_args(sys.argv[2:] if sys.argv[1:2] == ["guided"] else sys.argv[1:])
        try:
            wizard(**vars(options))
        except KeyboardInterrupt:
            print("\nStopped. Run again to continue where you left off.")
        return
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def vlm_opts(p):
        p.add_argument("--vlm-url", default=os.environ.get("VLM_URL", "http://localhost:11434/v1"),
                       help="OpenAI-compatible base URL (benchmark defaults to local LM Studio, others to Ollama).")
        p.add_argument("--model", default=os.environ.get("VLM_MODEL", "gemma4"), help="vision model name as your server lists it (e.g. `ollama list`)")
        p.add_argument("--api-key", default=os.environ.get("VLM_API_KEY", ""))
        p.add_argument("--timeout", type=int, default=300)

    a = sub.add_parser("analyze", help="analyze video(s) + funscript(s)")
    a.add_argument("inputs", nargs="+", help="video files or folders (script found by same name)")
    a.add_argument("--script", help="funscript path (single video only)")
    a.add_argument("--labels-csv", help="your corrected labels (default: <video>.labels.csv)")
    a.add_argument("--labels", help="comma-separated act vocabulary (default: built-in list)")
    a.add_argument("--window", type=float, default=10.0, help="seconds per analysis window")
    a.add_argument("--frames", type=int, default=4, help="frames sent to the VLM per window")
    a.add_argument("--width", type=int, default=640, help="frame width sent to the VLM")
    a.add_argument("--recheck", action="store_true", help="also classify the unlabelled gaps in a partial CSV")
    a.add_argument("--vlm-notes", action="store_true", help="still query the VLM for notes when labels csv exists")
    a.add_argument("--cache", default=DEFAULT_CACHE, help=f"where training is saved (default: {DEFAULT_CACHE})")
    vlm_opts(a)

    u = sub.add_parser("auto", help="train on a whole library: searches every sub-folder, skips what's already trained, "
                                    "then builds the library (made for running in Docker)")
    u.add_argument("inputs", nargs="*", default=[os.path.join(ROOT, "training")],
                   help="folders to search, including all their sub-folders (video and script found by the same name)")
    u.add_argument("--window", type=float, default=10.0, help="seconds per analysis window")
    u.add_argument("--frames", type=int, default=4, help="frames sent to the VLM per window")
    u.add_argument("--width", type=int, default=640, help="frame width sent to the VLM")
    u.add_argument("--cache", default=DEFAULT_CACHE, help=f"where training is saved (default: {DEFAULT_CACHE})")
    u.add_argument("--out", default=DEFAULT_OUT, help="where the motion library is written")
    u.add_argument("--taste", default=None, help="taste profile exported from the extension (default: handy-profile.json next to the cache)")
    u.add_argument("--max-motifs", type=int, default=60, help="phrases kept per act")
    u.add_argument("--recheck", action="store_true", help="revisit finished pairs, refresh stale predictions and fill gaps")
    u.add_argument("--no-build", action="store_true", help="train only; don't rebuild motion_library.json")
    u.add_argument("--limit", type=int, default=0, help="train at most this many new videos this run (0 = all)")
    u.add_argument("--unusable-limit", type=int, default=os.environ.get("HANDY_UNUSABLE_LIMIT") or "3", metavar="N",
                   help="stop after N consecutive videos with at least half their replies unusable (default 3, 0 continues)")
    u.add_argument("--watch", type=float, default=float(os.environ.get("WATCH_HOURS") or 0), metavar="HOURS", help="keep running: look for new files every N hours")
    u.add_argument("--port", type=int, default=int(os.environ.get("CONTROL_PORT") or 0),
                   help="serve a Pause / Resume page on this port (0 = off)")
    u.add_argument("--verbose", action="store_true", help="show every slice, not just one line per video")
    vlm_opts(u)

    r = sub.add_parser("review", help="open the label review page in your browser")
    r.add_argument("--cache", default=DEFAULT_CACHE)
    r.add_argument("--training", default=os.path.join(ROOT, "training"), help="folder with your videos")

    b = sub.add_parser("build", help="merge analyses into motion_library.json")
    b.add_argument("analyses", nargs="*", default=[DEFAULT_CACHE], help="analysis folders/files (default: all saved training)")
    b.add_argument("--out", default=DEFAULT_OUT)
    b.add_argument("--min-confidence", type=float, default=0.5)
    b.add_argument("--max-motifs", type=int, default=60, help="phrases kept per act")
    b.add_argument("--taste", default=None, help="taste profile exported from the extension (handy-profile.json): "
                                                 "phrases you liked are always kept, rejected ones left out")
    b.add_argument("--ignore", help="extra acts to leave out")
    b.add_argument("--summary-url", default="", help="OpenAI-compatible URL for condensing notes (optional)")
    b.add_argument("--summary-model", default="")
    vlm_opts(b)

    bench = sub.add_parser("benchmark", help="score fresh predictions against checked windows without changing training")
    bench.add_argument("--cache", default=DEFAULT_CACHE)
    bench.add_argument("--training", default=os.path.join(ROOT, "training"))
    bench.add_argument("--per-label", type=int, default=10)
    bench.add_argument("--report", help="optional new JSON file for the scores")
    bench.add_argument("--frames", type=int, default=4)
    bench.add_argument("--width", type=int, default=640)
    vlm_opts(bench)
    bench.set_defaults(model="", vlm_url="http://localhost:1234/v1")

    for action in (a, u, bench, b):
        action.add_argument("--consensus", action="store_true",
                            help="opt in to extra hybrid verification or export supported unknowns from saved evidence")
    for action in (a, u, bench):
        action.add_argument("--hybrid", action="store_true", help="combine the local frame classifier, VLM and script")
        action.add_argument("--device", choices=("cpu", "cuda"), default="cpu", help="hybrid classifier device")
    args = ap.parse_args()
    if getattr(args, "consensus", False) and args.cmd in ("build", "auto") and args.out == DEFAULT_OUT:
        args.out = os.path.join(os.path.dirname(DEFAULT_OUT), "motion_library.consensus.json")
    if getattr(args, "consensus", False) and args.cmd != "build" and (not args.hybrid or args.frames != 4):
        ap.error("Online --consensus requires --hybrid and --frames 4. Offline build uses stored evidence.")
    if args.cmd == "benchmark":
        if args.per_label < 1 or args.frames < 2 or args.width < 2:
            ap.error("Use --per-label >= 1 and --frames and --width >= 2.")
        if args.report and os.path.exists(args.report):
            ap.error("Choose a new report filename.")
        print(f"Benchmark sends sampled frames to {args.vlm_url}")
        return benchmark(args)
    if args.cmd == "auto" and args.unusable_limit < 0:
        ap.error("--unusable-limit must be zero or a positive integer.")
    if args.cmd in ("auto", "analyze"):
        if not math.isfinite(args.window) or args.window < 0.6 or args.frames < 2 or args.width < 2:
            ap.error("Use a window of at least 0.6 seconds, at least two frames and a positive width >= 2.")
        if args.recheck and not args.vlm_url:
            ap.error("--recheck requires a vision model.")
        if args.cmd == "auto" and args.recheck and (args.watch or args.limit):
            ap.error("Use --recheck for a single pass without --watch or --limit.")
    if args.cmd in ("analyze", "auto"):
        load_specialist(args)
    if args.cmd == "auto":
        sys.exit(auto_main(args))
    if args.cmd == "review":
        open_review(args.cache, args.training, wait_for_enter=False)
        return
    if args.cmd == "analyze":
        if args.vlm_url:
            print(f"Checking the model server at {args.vlm_url} (model: {args.model})...")
            err = self_test(args)
            if err:
                report(err)
                try:
                    names = list_models(args.vlm_url, args.api_key)
                    if names:
                        print("  Models this server offers: " + ", ".join(names))
                except Exception:  # noqa: BLE001
                    pass
                sys.exit(1)
            print("  OK\n")
        if run_analyze(args, args.inputs) is None:
            return
        print("\nNext: fix the review CSVs, then run:  python trainer.py build")
        flags = act_health(args.cache, load_acts(args.cache)[0])
        if flags:
            print("\nActs that would benefit from a better description (run the trainer with no options to add one):")
            for n, why in flags.items():
                print(f"  - {n}: {'; '.join(why)}")
    else:
        build(args)


if __name__ == "__main__":
    main()
