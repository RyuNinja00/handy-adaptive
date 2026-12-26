"""Opt-in, local reclassification. Only checked intervals supply targets."""
from collections import Counter, defaultdict
from pathlib import Path
import json
import os

import visual


def groups(records):
    """Keep transitive duplicates together across script, media and path aliases."""
    parent = {}
    def root(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    anchors = []
    for data, media in records:
        path = os.path.normcase(os.path.abspath(data["video"]))
        anchor = ("path", path)
        anchors.append(anchor)
        for pair in (("media", media), ("script", data["fingerprint"])):
            if pair[1]:
                parent[root(pair)] = root(anchor)
    return [root(x) for x in anchors]


def vote(head, x):
    """Require two distinct videos with similar checked examples, even for custom acts."""
    if len(head.groups) < 2:
        return None
    p = head.predict(x)
    label = p.get("label")
    if not label or not p["strong"]:
        return None
    nearby = {v for v, y in head.groups[label] if (x ^ y).bit_count() <= visual.BITS * .22}
    if len(nearby) < 2:
        return None
    return p


def calibrate(samples, check):
    """Estimate precision on external videos. One vote per predicted label per 12-second block."""
    by_source = sorted({r[0] for r in samples})
    folds = min(len(by_source), 12)
    trials = defaultdict(list)
    tested = offered = correct = 0
    for i in range(folds):
        check()
        held = set(by_source[i::folds])
        head = visual.Head([s[:4] for s in samples if s[0] not in held])
        if len(head.groups) < 2:
            continue
        seen = set()
        for src, true, x, old, start in visual.spread([s for s in samples if s[0] in held], 512):
            tested += 1
            p = vote(head, x)
            if not p:
                continue
            label = p["label"]
            offered += 1
            correct += label == true
            block = src, label, int(start//12)
            if block in seen:
                continue
            seen.add(block)
            trials[label].append((src, true, old, p["margin"]))
    scores = {}
    for label, rows in sorted(trials.items()):
        for margin in (.06, .10, .15):
            subset = [r for r in rows if r[3] >= margin]
            n = len(subset)
            sources = len({r[0] for r in subset})
            hits = sum(r[1] == label for r in subset)
            # Replacing a known answer needs direct evidence of winning disagreements.
            changed = [r for r in subset if r[2] and r[2] != label]
            wins = [r for r in changed if r[1] == label]
            qualified = n >= 20 and sources >= 3 and hits/n >= .95
            replace = (qualified and len(wins) >= 5 and len({r[0] for r in wins}) >= 2
                       and len(wins) == len(changed))
            if margin == .06 or qualified:
                scores[label] = dict(blocks=n, sources=sources, hits=hits, margin=margin,
                                     eligible=qualified, replace=replace, wins=len(wins),
                                     disagreements=len(changed))
            if qualified:
                break
    return dict(tested=tested, offered=offered, correct=correct, labels=scores)


class Refiner:
    def __init__(self, t, memory, emit, extract):
        self.t, self.memory, self.emit, self.extract = t, memory, emit, extract
        self.report = dict(version=1, decisions=[], counts=Counter())
        self.counts = self.report["counts"]
        self.sources = {}
        self.training_dir, self.index = None, {}

    def check(self):
        if self.t.STOP.check():
            raise self.t.StopRequested()

    def features(self, data, media, rows):
        result = self.memory.features(media)
        video = data["video"]
        todo = [w for w in rows if visual.bounds(w) not in result]
        if not todo:
            return result
        video, status = self.t.resolve_media(data, self.training_dir, self.index)
        if video and media and not data.get("visual_id") and not data.get("media_signature"):
            if media not in (visual.media_id(video), visual.media_id(video, data.get("video"))):
                video, status = None, "changed"
        available = bool(media and self.extract and video)
        if status != "ok":
            self.counts["media_" + status] += 1
        if available:
            for i, w in enumerate(todo, 1):
                self.check()
                if i == 1 or i % 5 == 0:
                    self.emit(f"Reading missing visual features · {i} of {len(todo)} in this video")
                x = self.extract(video, w)
                if x is not None:
                    self.memory.store(media, w["start"], w["end"], x)
                    result[visual.bounds(w)] = x
        self.counts["missing"] += sum(visual.bounds(w) not in result for w in todo)
        return result

    def blocked(self, path, w, label):
        why = self.t.inference_conflict(w, label)
        if why:
            self.report.setdefault("blocked", []).append(dict(source=Path(path).name, start=w["start"],
                end=w["end"], original=w["act"], label=label, reason=why))
            self.counts[why] += 1
        return why

    def validate(self):
        return calibrate(self.samples, self.check)

    def fit(self, files):
        records = []
        for path in files:
            self.check()
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            # Resolve legacy identity before computing a fallback grouping key.
            media = self.memory.source(data)
            if not media:
                video, _ = self.t.resolve_media(data, self.training_dir, self.index)
                if video:
                    media = self.memory.source(data, register=True, resolved=video)
            data["fingerprint"] = self.t.stored_fingerprint(data)
            data["windows"] = [w for w in data["windows"] if w.get("source") == "manual"]
            records.append((data, media))
        rows = {}
        for path, (data, media), group in zip(files, records, groups(records)):
            self.sources[path] = group, media
            by_act = defaultdict(list)
            for w in data["windows"]:
                if w.get("source") == "manual" and w["act"] not in visual.IGNORE:
                    by_act[w["act"]].append(w)
            selected = [w for items in by_act.values() for w in visual.spread(items, 96)]
            features = self.features(data, media, selected)
            for w in selected:
                key = visual.bounds(w)
                x = features.get(key)
                if x is None:
                    continue
                a = w.get("vlm") or {}
                old = a.get("act") if (a.get("vision_key") and not self.t.provisional(w)
                                      and not a.get("personal_route") and not a.get("invalid")
                                      and a.get("confidence", 0) >= .5) else None
                if old in self.t.IGNORE_DEFAULT:
                    old = None
                if (getattr(self, "compare_unknown", False) and a.get("act") == "unknown"
                        and a.get("vision_key") and not self.t.provisional(w) and not a.get("invalid")
                        and not a.get("personal_route") and "change" not in str(a.get("reason", "")).lower()):
                    old = "unknown"
                item = group, w["act"], x, old, w["start"]
                prior = rows.setdefault((group, key), item)
                if prior is not None and prior[1] != item[1]:
                    rows[group, key] = None
        self.samples = [r for r in rows.values() if r]
        self.emit("Checking personal matches on held-out videos")
        self.report.update(examples=len(self.samples), sources=len({r[0] for r in self.samples}),
                           **self.validate())
        self.report["eligible"] = [a for a, s in self.report["labels"].items() if s["eligible"]]
        self.check()

    def apply(self, path, data):
        self.check()
        src, media = self.sources[path]
        head = visual.Head([s[:4] for s in self.samples if s[0] != src])
        if len(head.groups) < 2:
            return {}
        candidates = [w for w in data["windows"] if w.get("source") in ("vlm", "none")
                      and w["act"] not in ("idle", "other") and w.get("features")
                      and not w["features"].get("hold") and w["end"]-w["start"] >= 2
                      and not self.t.provisional(w)]
        cached = self.features(data, media, candidates) if self.report["eligible"] else self.memory.features(media)
        result = {}
        for w in candidates:
            self.check()
            x = cached.get(visual.bounds(w))
            if x is None:
                continue
            self.counts["scored"] += 1
            p = vote(head, x)
            if not p or p["label"] == w["act"]:
                continue
            label = p["label"]
            rule = self.report["labels"].get(label, {})
            unknown = w["act"] == "unknown"
            if (label in self.t.IGNORE_DEFAULT or not rule.get("eligible") or p["margin"] < rule["margin"]
                    or (not unknown and not rule["replace"]) or self.blocked(path, w, label)):
                self.counts["deferred"] += 1
                continue
            points = w.get("strokes", [])
            if not self.t.features(points, w["start"]*1000, w["end"]*1000):
                continue
            result[visual.bounds(w)] = label
            self.counts["filled" if unknown else "replaced"] += 1
            self.report["decisions"].append(dict(source=Path(path).name, start=w["start"], end=w["end"],
                original=w["act"], label=label, margin=p["margin"], similarity=p["similarity"],
                reason="Cross-video match" if unknown else "Cross-video match and validated corrections"))
        return result


def run(t, cache, output, memory, emit, extract=None, taste=None, adaptive=False, training_dir=None):
    from types import SimpleNamespace
    if adaptive:
        from adaptive import Adaptive
        refiner = Adaptive(t, memory, emit, extract)
    else:
        refiner = Refiner(t, memory, emit, extract)
    refiner.training_dir = training_dir
    emit("Learning from saved checks across all videos")
    t.build(SimpleNamespace(analyses=[str(cache)], out=str(output), min_confidence=.5, max_motifs=60,
                            ignore=None, taste=taste, summary_url="", summary_model="", model="", api_key="",
                            consensus=True, refiner=refiner))
    return refiner.report
