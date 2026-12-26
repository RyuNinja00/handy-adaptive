"""Opt-in source-balanced visual matching and error-specific correction rules."""
from collections import defaultdict
from pathlib import Path
import visual
import refine


class Neighbors:
    """Each source contributes at most one neighbor to a class, regardless of clip length."""
    def __init__(self, samples):
        self.groups = defaultdict(lambda: defaultdict(list))
        for src, label, x, *_ in samples:
            self.groups[label][src].append(x)

    def predict(self, x):
        if x is None or len(self.groups) < 2:
            return None
        ranked = []
        for label, sources in self.groups.items():
            distances = sorted(min((x ^ y).bit_count() for y in views) for views in sources.values())
            ranked.append((distances[0], label, distances[1] if len(distances)>1 else visual.BITS))
        ranked.sort()
        first, label, second = ranked[0]
        # Even a single counterexample from a rival class can veto a close decision.
        gap = (ranked[1][0] - second)/visual.BITS
        if second > .22*visual.BITS or gap < .06:
            return None
        return dict(label=label, margin=round(gap, 5), similarity=round(1-first/visual.BITS, 5),
                    support=round(1-second/visual.BITS, 5))


def rules(trials):
    """Count a block as wrong if ANY accepted example in that block is wrong."""
    scores = {}
    for label, rows in sorted(trials.items()):
        for margin in (.06, .10, .15, .20):
            blocks, pairs = {}, defaultdict(dict)
            for src, true, old, start, gap in rows:
                if gap < margin:
                    continue
                key = (src, int(start//12))
                blocks[key] = blocks.get(key, True) and true == label
                if old and old not in ("unknown", label):
                    pair = pairs[old]
                    pair[key] = pair.get(key, True) and true == label
            n = len(blocks)
            hits = sum(blocks.values())
            videos = len({k[0] for k in blocks})
            eligible = n >= 20 and videos >= 3 and hits/n >= .95
            # No single source should hide poor performance on smaller ones.
            if eligible:
                per_source = defaultdict(list)
                for (src, _), ok in blocks.items():
                    per_source[src].append(ok)
                eligible = all(sum(v)/len(v) >= .90 for v in per_source.values())
            allowed = sorted(old for old, results in pairs.items() if eligible and len(results)>=5
                             and len({k[0] for k in results})>=2 and all(results.values()))
            if margin == .06 or eligible:
                scores[label] = dict(blocks=n, hits=hits, sources=videos, margin=margin,
                                     eligible=eligible, replace=bool(allowed), replace_from=allowed)
            if eligible:
                break
    return scores


def calibrate(samples, check):
    sources = sorted({s[0] for s in samples})
    trials = defaultdict(list)
    tested = offered = correct = 0
    folds = min(len(sources), 8)
    for i in range(folds):
        check()
        held = set(sources[i::folds])
        head = Neighbors(s for s in samples if s[0] not in held)
        if len(head.groups) < 2:
            continue
        test = [s for s in samples if s[0] in held]
        for j, (src, true, x, old, start) in enumerate(visual.spread(test, 512)):
            if j % 16 == 0:
                check()
            tested += 1
            p = head.predict(x)
            if p:
                offered += 1
                correct += p["label"] == true
                trials[p["label"]].append((src, true, old, start, p["margin"]))
    return dict(tested=tested, offered=offered, correct=correct, labels=rules(trials))


def accept(p, scores, old):
    if p:
        rule = scores.get(p["label"])
        if rule and rule["eligible"] and p["margin"] >= rule["margin"]:
            return old == "unknown" or old in rule["replace_from"]
    return False


def audit(samples, check):
    """Nested group evaluation. The outer test videos never set their own thresholds."""
    sources = sorted({r[0] for r in samples})
    counts = dict(tested=0, changed=0, gained=0, lost=0, before=0, after=0, unresolved=0, per_label={})
    if len(sources) < 4:
        return counts
    for i in range(4):
        check()
        held = set(sources[i::4])
        test = [s for s in samples if s[0] in held and s[3]]
        if not test:
            continue
        train = [s for s in samples if s[0] not in held]
        head = Neighbors(train)
        scores = calibrate(train, check)["labels"]
        for _, true, x, old, _ in visual.spread(test, 256):
            check()
            p = head.predict(x)
            prediction = p["label"] if accept(p, scores, old) else old
            for label in sorted({true, prediction} - {"unknown"}):
                metric = counts["per_label"].setdefault(label, dict(actual=0, predicted=0, correct=0))
                metric["actual"] += true == label
                metric["predicted"] += prediction == label
                metric["correct"] += true == prediction == label
            counts["tested"] += 1
            counts["changed"] += prediction != old
            counts["before"] += old == true
            counts["after"] += prediction == true
            counts["gained"] += old != true and prediction == true
            counts["lost"] += old == true and prediction != true
            counts["unresolved"] += prediction == "unknown"
    return counts


def bridge(t, rows, i, cached):
    """One short gap between actual checks. Never propagate an automatic decision."""
    if not 0 < i < len(rows)-1:
        return None
    left, w, right = rows[i-1:i+2]
    label = left["act"]
    a = w.get("vlm") or {}
    if (w["act"] != "unknown" or w.get("source") != "vlm" or w["end"]-w["start"] > 3.1
            or left.get("source") != "manual" or right.get("source") != "manual"
            or right["act"] != label or label not in t.CONTACTS
            or abs(left["end"]-w["start"]) > .01 or abs(right["start"]-w["end"]) > .01
            or a.get("act") != "unknown" or a.get("frame_count") != 4
            or a.get("invalid") is not False or not a.get("vision_key") or t.provisional(w)
            or "change" in str(a.get("reason","")).lower()
            or a.get("contacts") != [t.CONTACTS[label]]*4):
        return None
    import hybrid
    trace = a.get("hybrid") or {}
    if not t.unanimous_family(trace) or label not in hybrid.FAMILIES.get(trace["winner"], set()):
        return None
    # Fine depth and orientation disputes must not be settled by temporal proximity.
    if label == "oral_manual" or t.inference_conflict(w, label):
        return None
    if label in hybrid.POSES.values():
        observations = trace.get("observations", [])
        if len(observations) != 4 or any(hybrid.POSES.get(o) != label for o in observations):
            return None
    if label == "titjob" and not t.supports(a.get("verification") or [], "between_breasts"):
        return None
    xs = [cached.get(visual.bounds(r)) for r in (left, w, right)]
    if None in xs:
        return None
    distance = max((xs[1]^y).bit_count() for y in (xs[0],xs[2]))/visual.BITS
    if distance <= .10:
        return dict(label=label, similarity=round(1-distance, 4), reason="Two adjacent checks, matching contact and four specialist votes")


class Adaptive(refine.Refiner):
    compare_unknown = True

    def validate(self):
        self.report["version"] = 2
        self.report["adaptive"] = True
        self.report["queue"] = []
        self.emit("Testing correction rules on separate videos")
        self.report["audit"] = audit(self.samples, self.check)
        self.report["support"] = {label: len({s[0] for s in self.samples if s[1] == label})
                                  for label in sorted({s[1] for s in self.samples})}
        return calibrate(self.samples, self.check)

    def apply(self, path, data):
        self.check()
        src, media = self.sources[path]
        head = Neighbors(s for s in self.samples if s[0] != src)
        rows = data["windows"]
        candidates = [(i,w) for i,w in enumerate(rows) if w.get("source") in ("vlm", "none")
                      and w["act"] not in ("idle","other") and w.get("features")
                      and not w["features"].get("hold") and w["end"]-w["start"] >= 2
                      and not self.t.provisional(w)]
        # Cold start: only read missing frames near actual checks until classes qualify.
        need = [w for i,w in candidates if self.report["eligible"] or
                (0<i<len(rows)-1 and w["act"]=="unknown" and rows[i-1].get("source")=="manual"
                 and rows[i+1].get("source")=="manual")]
        cached = self.features(data, media, need)
        changes, review = {}, []
        for i, w in candidates:
            self.check()
            key = visual.bounds(w)
            x = cached.get(key)
            old = w["act"]
            if x is not None:
                self.counts["scored"] += 1
            p = head.predict(x)
            if p and p["label"] == old:
                continue
            gap = bridge(self.t, rows, i, cached)
            conflict = gap and p and p["label"] != gap["label"]
            choice = None
            if not conflict:
                if p and p["label"] not in self.t.IGNORE_DEFAULT and accept(p,self.report["labels"],old):
                    choice = dict(p, reason="Independent video matches" if old=="unknown" else "Validated correction pair")
                elif gap:
                    choice = gap
            if choice and self.blocked(path, w, choice["label"]):
                choice = None
            if not choice:
                if p:
                    self.counts["deferred"] += 1
                if p or old == "unknown":
                    score = 4 if conflict else 3 if p and old!="unknown" else 2 if p else 1
                    review.append((score, w, p, x))
                continue
            if not self.t.features(w.get("strokes", []), w["start"]*1000, w["end"]*1000):
                continue
            changes[key] = choice["label"]
            self.counts["filled" if old=="unknown" else "replaced"] += 1
            if "margin" not in choice:
                self.counts["bridged"] += 1
            self.report["decisions"].append(dict(source=Path(path).name, start=w["start"], end=w["end"],
                                                  original=old, **choice))
        # Keep a small, diverse queue local. No filenames or timestamps in the export.
        picked = []
        for score, w, p, x in sorted(review, key=lambda r:-r[0]):
            if any(abs(w["start"]-time)<15 or (x is not None and y is not None and
                   (x^y).bit_count()<.10*visual.BITS) for time,y in picked):
                continue
            picked.append((w["start"],x))
            self.report["queue"].append(dict(video=Path(path).name[:-len(".analysis.json")], start=w["start"],
                current=w["act"], candidate=p["label"] if p else "", priority=score, rank=len(picked)))
            if len(picked)>=3:
                break
        return changes
