"""Opt-in local vision trials. Neither Workshop nor the audit can start inference."""
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import os
import time
import urllib.request

from audit import BASE, FIXED, digest, motion, records, summary, t, visual


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def endpoint(port, model):
    if not 1 <= port <= 65535 or not model.strip():
        raise ValueError("A local port and model name are required.")
    return SimpleNamespace(vlm_url=f"http://127.0.0.1:{port}/v1", model=model,
                           api_key=os.environ.get("HANDY_RESEARCH_KEY", ""), timeout=180,
                           urlopen=urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect()).open)


def candidates(cache, root, per_label, acts):
    """Never infer against a relocated, unverified or ambiguous source."""
    pool = defaultdict(dict)
    skipped = defaultdict(int)
    for _, data, group in records(cache):
        checked = [w for w in data["windows"] if w["source"] == "manual"]
        if not checked:
            continue
        video = Path(data["video"])
        try:
            if (not video.is_absolute() or not video.resolve().is_relative_to(root)
                    or video.suffix.lower() not in t.VIDEO_EXT or not video.is_file()
                    or visual.media_id(str(video)) != data.get("visual_id")):
                skipped["unverified_or_outside_root"] += len(checked)
                continue
        except OSError:
            skipped["unavailable"] += len(checked)
            continue
        ext = t.stored_ext(data)
        for w in checked:
            if w["act"] not in acts or w["act"] == "oral_unspecified":
                skipped["broad_or_unconfigured"] += 1
                continue
            trial = motion(ext, w)
            if not trial or not w.get("features"):
                skipped["motion_ineligible"] += 1
                continue
            key = digest([group, visual.bounds(w)])
            value = (video, data["visual_id"], w, trial[0], digest(group))
            if key in pool[w["act"]]:
                skipped["duplicate"] += 1
            pool[w["act"]].setdefault(key, value)
    ambiguous = set()
    seen = set()
    for rows in pool.values():
        ambiguous.update(seen.intersection(rows))
        seen.update(rows)
    sample = []
    for label, rows in sorted(pool.items()):
        keys = sorted(set(rows)-ambiguous)
        skipped["conflicting_checks"] += len(rows)-len(keys)
        # Spread selections over groups before taking more from the same group.
        sources = defaultdict(list)
        for key in keys:
            sources[rows[key][-1]].append(key)
        chosen = sorted((rank, key) for seq in sources.values() for rank, key in enumerate(seq))
        skipped["over_limit"] += max(0, len(chosen)-per_label)
        sample.extend((key, *rows[key]) for _, key in chosen[:per_label])
    if not sample:
        raise ValueError("No eligible checks with verified original media in this root. "
                         "Check the original paths, visual IDs and motion span. See research/README.md.")
    return sample, dict(skipped)


def trial(cache, root, port, model, per_label, mode):
    if per_label < 1 or mode not in ("fixed", "guided"):
        raise ValueError("Choose a positive per-label limit and a valid sampling mode.")
    args = endpoint(port, model)
    args.acts, _ = t.load_acts(str(cache))
    args.hints = {}
    rows, skipped = candidates(cache, root.resolve(strict=True), per_label, args.acts)
    print(f"Testing {len(rows)} checked intervals on loopback port {port}.", flush=True)
    results = {}
    start = time.monotonic()
    for key, video, identity, w, guided, group in rows:
        s, e = w["start"], w["end"]
        times = [s+(e-s)*f for f in (FIXED if mode == "fixed" else guided)]
        if visual.media_id(str(video)) != identity:
            raise ValueError("Media changed during trial. Check inputs before retrying.")
        frames = t.grab_many(str(video), times, 640)
        if len(frames) != 4 or not all(frames):
            raise ValueError("Frame extraction failed. Check FFmpeg, decoding and video availability.")
        try:
            answer = t.vlm_query(args, frames, s, e, w["features"], list(args.acts))
        except t.VLMError as error:
            raise ValueError(f"Local vision request failed (HTTP {error.status}). "
                             "Check model, vision projector, port and authentication.") from None
        invalid = bool(answer.get("invalid"))
        label = answer["act"] if not invalid and answer.get("confidence", 0) >= .5 else "unknown"
        results[key] = dict(truth=digest(w["act"]), source=group, input=digest([identity,s,e,w["features"]]),
                            frames=digest([sha256(f).hexdigest() for f in frames]),
                            prediction=None if label == "unknown" else digest(label), invalid=invalid)
    if all(v["invalid"] for v in results.values()):
        raise ValueError("All model replies were invalid. Check structured vision support.")
    return dict(protocol=1, baseline=BASE, menu=digest(args.acts), model=digest(model),
                mode=mode, skipped=skipped, seconds=round(time.monotonic()-start, 2), rows=results)


def compare_vision_models(a, b):
    if any(x.get("protocol") != 1 or x.get("baseline") != BASE for x in (a,b)):
        raise ValueError("Incompatible trial version.")
    if a["menu"] != b["menu"] or not a["rows"] or a["rows"].keys() != b["rows"].keys():
        raise ValueError("Trial samples or label menus differ. Repeat both on the same inputs.")
    same_mode = a["mode"] == b["mode"]
    if not same_mode and a["model"] != b["model"]:
        raise ValueError("Compare one change at a time. Keep model or schedule fixed.")
    changes = defaultdict(int)
    pairs = [[], []]
    sources = set()
    for key, x in a["rows"].items():
        y = b["rows"][key]
        if (any(x[k] != y[k] for k in ("input","truth","source"))
                or (same_mode and x["frames"] != y["frames"])):
            raise ValueError("Trial evidence differs. Check media, labels and frame decoding.")
        sources.add(x["source"])
        states = []
        for seq, r in zip(pairs, (x, y)):
            seq.append((r["truth"], r["prediction"] or "unknown"))
            states.append("abstain" if r["prediction"] is None else
                          "correct" if r["prediction"] == r["truth"] else "wrong")
        changes[" to ".join(states)] += 1
    def result(i, run):
        return dict(**summary(pairs[i]), seconds=float(run["seconds"]),
                    invalid_in_abstentions=sum(bool(r["invalid"]) for r in run["rows"].values()))
    return dict(comparison="same frames" if same_mode else "different schedules, same model ID",
                sources=len(sources), first=result(0,a), second=result(1,b), changes=dict(changes))

