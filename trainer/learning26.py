"""Opt-in personal learning. No network, no writes to labels or source analyses."""
import hashlib
import json
import os
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

import numpy as np

import hybrid
import personal as prev
import visual
import sequence28
import recovery27 as recovery_rules


def family(label):
    if label in hybrid.ORAL | {"oral_manual", "oral_tip", "oral_sucking_tip", "oral_unspecified"}:
        return ("group", "oral")
    if label in set(hybrid.POSES.values()) | {"intercourse"}:
        return ("group", "position")
    return ("single", label)


class Head:
    """Source-balanced ridge. Switch to a feature-space solve for large archives."""
    def __init__(self, samples):
        self.labels = sorted({s.label for s in samples})
        if len(self.labels) < 2:
            return
        indices = {label: i for i, label in enumerate(self.labels)}
        families = sorted({family(label) for label in self.labels})
        self.groups = np.array([families.index(family(l)) for l in self.labels])
        self.members = np.eye(len(families), dtype=np.float32)[self.groups]
        sizes = Counter((s.source, s.label) for s in samples)
        sources = Counter(label for _, label in sizes)
        # All checks contribute. Reduce correlated repeats without discarding rare views.
        power = np.array([(sizes[s.source, s.label]*sources[s.label])**-.25
                          for s in samples], dtype=np.float32)
        power /= np.sqrt(np.mean(power**2))
        dim = samples[0].x.size
        def batch(start, stop):
            rows = samples[start:stop]
            weight = power[start:stop, None]
            y = np.zeros((len(rows), len(indices)), np.float32)
            y[np.arange(len(rows)), [indices[s.label] for s in rows]] = 1
            return np.stack([s.x for s in rows])*weight, y*weight
        if len(samples) <= dim:
            x, y = batch(0, len(samples))
            gram = x @ x.T
            gram.flat[::len(gram)+1] += .35
            self.weights = x.T @ np.linalg.solve(gram, y)
        else:
            gram = np.zeros((dim, dim), np.float32)
            rhs = np.zeros((dim, len(indices)), np.float32)
            for i in range(0, len(samples), 1024):
                x, y = batch(i, i+1024)
                gram += x.T @ x
                rhs += x.T @ y
            gram.flat[::dim+1] += .35
            self.weights = np.linalg.solve(gram, rhs)

    def predict(self, X):
        if len(self.labels) < 2:
            return [None]*len(X)
        fine = X @ self.weights
        # Shared ridge targets are linear. Summed subtype coefficients fit the
        # corresponding family target with exactly the same regularization.
        broad = fine @ self.members
        out = []
        for scores, coarse in zip(fine, broad):
            winning = int(np.argmax(coarse))
            best = int(np.argmax(np.where(self.groups == winning, scores, -np.inf)))
            gap = float(scores[best] - np.max(np.delete(scores, best)))
            if len(coarse) > 1:
                gap = min(gap, float(coarse[winning] - np.max(np.delete(coarse, winning))))
            out.append((self.labels[best], round(gap, 5), round(float(scores[best]), 5)))
        return out


def trials(samples, check, model=Head):
    """Source-exclusive folds, including aliases of the same recording."""
    sources = sorted({s.source for s in samples})
    for i in range(min(5, len(sources))):
        check()
        held = set(sources[i::5])
        head = model([s for s in samples if s.source not in held])
        test = [s for s in samples if s.source in held]
        for j in range(0, len(test), 256):
            rows = test[j:j+256]
            yield from zip(rows, head.predict(np.stack([s.x for s in rows])))


def summarize(results):
    counts, errors = {}, Counter()
    for s, pred in results:
        def stats(label):
            return counts.setdefault(label, dict(actual=0, predicted=0, correct=0))
        stats(s.label)["actual"] += 1
        if pred and pred[1] >= .12 and pred[2] >= .35:
            label = pred[0]
            stats(label)["predicted"] += 1
            stats(label)["correct"] += label == s.label
            if label != s.label:
                errors[s.label, label] += 1
    return dict(tested=sum(m["actual"] for m in counts.values()),
                offered=sum(m["predicted"] for m in counts.values()),
                correct=sum(m["correct"] for m in counts.values()),
                proposals=counts, confusions=[dict(actual=a, proposed=b, count=n)
                                             for (a, b), n in errors.most_common()])


def neighbors(t, rows, i):
    """Two original model reads only. Never trust a corrected label or propagate a fill."""
    if not 0 < i < len(rows)-1:
        return None
    left, w, right = rows[i-1:i+2]
    if (abs(left["end"]-w["start"]) > .02 or abs(w["end"]-right["start"]) > .02
            or any(prev.boundary(t, v) for v in (left, w, right))):
        return None
    labels = []
    for v in (left, right):
        a = v.get("vlm") or {}
        label = a.get("act")
        if (not label or label in t.IGNORE_DEFAULT or not a.get("vision_key")
                or a.get("personal_route") or (a.get("confidence") or 0) < .85
                or t.inference_conflict(v, label)):
            return None
        labels.append(label)
    return labels[0] if labels[0] == labels[1] else None


def evidence(t, w, label):
    """Collect independent diagnostics. Silence from a camera isn't a contrary vote."""
    a = w.get("vlm") or {}
    h = a.get("hybrid") or {}
    primary = t.inference_conflict(w, label)
    hard, weak = [], []
    if primary in ("invalid_evidence", "activity_change", "chest_unverified"):
        hard.append(primary)
    if label not in t.CONTACTS:
        return hard, weak
    expected = t.CONTACTS[label]
    contacts = a.get("contacts") or []
    if any(c not in (expected, "unclear") for c in contacts):
        hard.append("contradictory_contact")
    elif not t.supports(contacts, expected):
        weak.append("limited_contact")
    winner = h.get("winner")
    if winner in hybrid.FAMILIES and label not in hybrid.FAMILIES[winner]:
        hard.append("specialist_conflict")
    # Evaluate the independent depth/pose gate even if contact was checked first.
    if label in hybrid.ORAL or label in hybrid.POSES.values():
        probe = dict(w, vlm=dict(a, contacts=[expected]*4))
        subtype = t.inference_conflict(probe, label)
        if subtype in ("position_unconfirmed", "depth_unconfirmed"):
            obs = h.get("observations") or []
            times = h.get("times") or []
            if (len(obs) != len(times) or len(times) != len(set(times))
                    or any(type(v) not in (float, int) or not np.isfinite(v) for v in times)):
                hard.append("invalid_observations")
            if label in hybrid.ORAL:
                # Never infer depth solely from surrounding intervals.
                hard.append(subtype)
            elif any(o != "hidden" and hybrid.POSES.get(o) != label for o in obs):
                hard.append("contradictory_position")
            else:
                weak.append(subtype)
    if primary and not hard and not weak:
        hard.append(primary)
    return hard, weak


def recovery(t, w, kind, p):
    """Only permit a sparse read with independent corroboration in this interval."""
    label, gap, top = p
    a = w.get("vlm") or {}
    h = a.get("hybrid") or {}
    if (kind != "dense" or not a.get("vision_key") or a.get("personal_route")
            or label not in t.CONTACTS or label == "titjob" or gap < .20 or top < .50
            or not 2 <= w["end"]-w["start"] <= 5 or not w.get("features")
            or w["features"].get("hold")
            or not t.features(w.get("strokes", []), w["start"]*1000, w["end"]*1000)):
        return False
    hard, weak = evidence(t, w, label)
    if hard or not weak or t.CONTACTS[label] not in (a.get("contacts") or []):
        return False
    if label not in hybrid.FAMILIES.get(h.get("winner"), set()):
        return False
    if "position_unconfirmed" in weak:
        return (w.get("_neighbors") == label and
                any(hybrid.POSES.get(o) == label for o in h.get("observations", [])))
    return True


def calibrate(t, results, mode="strict"):
    rules = prev.rulebook(t, results)
    # Keep sparse-evidence qualification separate from clear-view precision.
    for label, rule in rules.items():
        cases = [(s, p) for s, p in results if p and p[0] == label and s.old == "unknown"
                 and recovery(t, s.row, s.kind, p)]
        for margin in (.20, .30, .45, .60):
            blocks = {}
            for s, p in cases:
                if p[1] >= margin:
                    key = (s.source, int(s.row["start"]//12))
                    blocks[key] = blocks.get(key, True) and s.label == label
            sources = Counter(src for src, _ in blocks)
            ok = (len(blocks) >= 10 and all(blocks.values())
                  and sum(n >= 2 for n in sources.values()) >= 2)
            if margin == .20 or ok:
                rule["recovery"] = dict(eligible=ok, blocks=len(blocks), hits=sum(blocks.values()),
                                        sources=len(sources), margin=margin)
            if ok:
                break
    if mode in recovery_rules.MODES:
        recovery_rules.calibrate(t, results, rules)
    return rules


def decide(t, w, kind, p, rules, old, mode):
    if mode in recovery_rules.MODES:
        if old != "unknown":
            return ["existing_label"], "abstain"
        issues, route = decide(t, w, kind, p, rules, old, "supported")
        if not issues or not p:
            return issues, route
        if recovery_rules.supported(t, w, kind, p):
            if rules.get(p[0], {}).get("validated", {}).get("eligible"):
                return [], "validated"
            issues.append("unknown_validation")
        return issues, route
    if not p:
        return ["no_prediction"], "abstain"
    label, gap, top = p
    rule = rules.get(label, {})
    hard, weak = evidence(t, w, label)
    issues = list(hard + weak)
    if label in t.IGNORE_DEFAULT:
        issues.append("non_motion_prediction")
    if kind not in ("dense", "compact"):
        issues.append("no_visual_features")
    if (w["end"]-w["start"] < 2 or not w.get("features") or w["features"].get("hold")
            or not t.features(w.get("strokes", []), w["start"]*1000, w["end"]*1000)):
        issues.append("insufficient_motion")
    if label == old:
        issues.append("agrees")
    if old != "unknown" and old != label and old not in rule.get("replace_from", []):
        issues.append("unvalidated_correction_pair")
    if weak and not hard and mode == "supported" and old == "unknown":
        route = rule.get("recovery", {})
        if recovery(t, w, kind, p):
            if route.get("eligible") and gap >= route["margin"] and issues == weak:
                return [], "corroborated"
            issues.append("sparse_validation")
        else:
            issues.append("needs_corroboration")
    if not rule.get("eligible"):
        issues.append("needs_validation")
    if gap < rule.get("margin", .12) or top < .35:
        issues.append("weak_margin")
    return issues, "strict" if not issues else "abstain"


def audit(t, samples, check, mode):
    """Global fits exclude test recordings. Local retrieval excludes guarded time blocks."""
    out = dict(tested=0, changed=0, before=0, after=0, gained=0, lost=0,
               unresolved=0, accepted_errors=0, abstained=0, per_label={})
    if mode in recovery_rules.MODES:
        out.update(unknowns=0, validation_errors=Counter(), comparison={key: dict(filled=0, errors=0) for key in ("v26", "v27")})
    sequence = mode in sequence28.MODES
    if sequence:
        out.update(sequence_errors=Counter(), sequence_routes=Counter(), depth=Counter(tested=0, correct=0, errors=0, skipped=0))
        out["comparison"]["v28"] = dict(filled=0,errors=0)
        anchors = sequence28.Anchors(samples)
    sources = sorted({s.source for s in samples})
    if len(sources) < 3:
        return out
    for i in range(min(4, len(sources))):
        check()
        held = set(sources[i::4])
        train = [s for s in samples if s.source not in held]
        test = [s for s in samples if s.source in held and s.old]
        if not test:
            continue
        inner = list(trials(train, check))
        rules = calibrate(t, inner, mode)
        engine = sequence28.Engine(t, inner) if sequence else None
        head = Head(train)
        for j in range(0, len(test), 256):
            rows = test[j:j+256]
            for s, p in zip(rows, head.predict(np.stack([s.x for s in rows]))):
                if sequence and s.label in hybrid.ORAL:
                    depth = out["depth"]
                    depth["tested"] += 1
                    vote = engine.depth.predict(s.row)
                    depth["skipped" if vote is None else "correct" if vote==s.label else "errors"] += 1
                blocked, route = decide(t, s.row, s.kind, p, rules, s.old, mode)
                y = s.old if blocked else p[0]
                if mode in recovery_rules.MODES and s.old == "unknown":
                    out["unknowns"] += 1
                    if route == "validated" and y != s.label:
                        out["validation_errors"][y] += 1
                    previous, _ = decide(t, s.row, s.kind, p, rules, s.old, "supported")
                    for key, skip in (("v26", previous), ("v27", blocked)):
                        if not skip:
                            out["comparison"][key]["filled"] += 1
                            out["comparison"][key]["errors"] += int(p[0] != s.label)
                    if sequence:
                        if blocked:
                            extra, votes = engine.propose(s,p,anchors)
                            if extra:
                                blocked, y = [], p[0]
                                out["sequence_routes"][extra] += 1
                                if y != s.label:
                                    out["sequence_errors"][extra] += 1
                        if not blocked:
                            out["comparison"]["v28"]["filled"] += 1
                            out["comparison"]["v28"]["errors"] += int(y != s.label)
                out["tested"] += 1
                out["changed"] += y != s.old
                out["before"] += s.old == s.label
                out["after"] += y == s.label
                out["gained"] += y == s.label and y != s.old
                out["lost"] += y != s.label and s.old == s.label
                out["accepted_errors"] += y != s.label and y != s.old
                out["unresolved"] += y == "unknown"
                out["abstained"] += bool(blocked)
                for name in {y, s.label} - {"unknown"}:
                    m = out["per_label"].setdefault(name, dict(actual=0, predicted=0, correct=0))
                    m["actual"] += s.label == name
                    m["predicted"] += y == name
                    m["correct"] += y == name == s.label
    return out


def benchmark(t, samples, cache, check):
    """Lock both training and test cohorts. Never resurrect an edited/unchecked target."""
    path = cache / "benchmark-026.json"
    by_id = {}
    for s in samples:
        identity = [s.row["_recording"], visual.bounds(s.row), s.label, s.kind]
        key = hashlib.sha256(json.dumps(identity).encode()+s.x.tobytes()).hexdigest()
        by_id[key] = s
    if not path.exists():
        if len({s.source for s in samples}) < 3 or len({s.label for s in samples}) < 2:
            return dict(status="Need three recordings and two labels")
        t.write_json(str(path), [[key, s.source] for key, s in by_id.items()])
    frozen = json.loads(path.read_bytes())
    group, original, rows = {}, {}, []
    for key, src in frozen:
        s = by_id.get(key)
        if (s is None or group.setdefault(s.source, src) != src
                or original.setdefault(src, s.source) != s.source):
            return dict(status="Fixed set changed. Keep the old benchmark or rename benchmark-026.json to start a new one.")
        rows.append(prev.Check(src, s.label, s.x, s.row, s.old, s.kind))
    result = dict(status="Fixed checks", size=len(rows))
    for version, model in [("baseline", prev.Head), ("current", Head)]:
        stats = summarize(trials(rows, check, model))
        result[version] = {k: stats[k] for k in ("tested", "offered", "correct")}
    return result


class Personal26(prev.Personal):
    def __init__(self, t, memory, emit, extract, training_dir, mode, quick=False):
        super().__init__(t, memory, emit, extract, training_dir, quick)
        if mode not in ("strict", "supported", *recovery_rules.MODES):
            raise ValueError("Unknown personal classifier mode")
        self.mode = mode
        self.report.update(version=4, mode=mode, blockers={}, evidence_counts=Counter())
        self.admitted = {}
        self.verifier = None
        self.engine = None
        self.sequence = mode in sequence28.MODES
        self.last_data = None
        if mode in recovery_rules.MODES:
            self.report.update(release="0.27", routes=Counter(), verification=Counter())

        if self.sequence:
            self.report.update(release="0.28", retention={}, verification_detail=Counter())

    def annotate(self, data, i):
        extra = {}
        if self.sequence:
            if data is not self.last_data:
                self.last_data, self.span = data, sequence28.span(data)
            extra.update(_context=sequence28.context(self.t,data["windows"],i), _span=self.span)
        return dict(data["windows"][i], _neighbors=neighbors(self.t, data["windows"], i),
                    **extra, _video=data["video"], _recording=data.get("fingerprint") or self.t.stored_fingerprint(data))

    def fit(self, files):
        self.emit("Reading checked examples and cached features")
        self.samples = samples = self.collect(files, None)
        self.full = Head(samples)
        support = defaultdict(set)
        for s in samples:
            support[s.label].add(s.source)
        self.report.update(examples=len(samples), fitted=len(samples), sources=len({s.source for s in samples}),
                           support={k: len(v) for k, v in support.items()},
                           features=Counter(s.kind for s in samples))
        self.heads = {}
        if self.preview:
            self.report.update(labels={}, eligible=[], confusions=[])
            return
        self.emit("Comparing 0.25 and 0.26 on a fixed set of checks")
        self.report["fixed"] = benchmark(self.t, samples, self.memory.cache, self.check)
        self.emit("Calibrating each category on held-out recordings")
        results = list(trials(samples, self.check))
        self.report.update(summarize(results))
        labels = calibrate(self.t, results, self.mode)
        self.emit("Testing rules with independent recordings")
        self.report["audit"] = audit(self.t, samples, self.check, self.mode)
        # A failed outer test vetoes the new rule for this category.
        # Keep the pre-veto errors in the report instead of hiding misses.
        for name in self.report["audit"].get("validation_errors", {}):
            labels[name]["validated"].update(eligible=False, veto=True)
        if self.sequence:
            self.engine = sequence28.Engine(self.t,results)
            for route in self.report["audit"]["sequence_errors"]:
                self.engine.rules[route].update(eligible=False, veto=True)
            self.report.update(sequence_rules=self.engine.rules, weights=self.engine.weights)
            for route,rule in self.engine.rules.items():
                if rule["eligible"]:
                    for label in rule["labels"]:
                        labels[label].setdefault("sequence_routes",[]).append(route)
            if self.verifier:
                self.verifier.engine = self.engine
        if self.verifier:
            self.verifier.prepare(results, labels, self.sources, decide, self.report)
        self.report.update(labels=labels, eligible=[name for name, r in labels.items()
                           if r["eligible"] or self.mode != "strict" and r["recovery"]["eligible"]
                           or r.get("validated", {}).get("eligible") or r.get("sequence_routes")])
        self.folds = {src: i % 5 for i, src in enumerate(sorted({s.source for s in samples}))}

    def admits(self, w, label):
        # Only allow the exact in-memory window validated during this build.
        return self.admitted.get(id(w)) == label

    def apply(self, path, data):
        self.check()
        self.admitted.clear()
        src, media = self.sources[path]
        sid = Path(path).name.removesuffix(".analysis.json")
        rows = data["windows"]
        selected = {i for i, w in enumerate(rows) if w.get("source") in ("vlm", "none")
                    and w["act"] not in ("idle", "other") and not (w.get("features") or {}).get("hold")}
        if not selected:
            return {}
        local = [s for s in self.samples if s.source == src]
        head = self.full
        if local and not self.preview:
            fold = self.folds[src]
            if fold not in self.heads:
                self.heads[fold] = Head([s for s in self.samples if self.folds[s.source] != fold])
            head = self.heads[fold]
        guesses = {}
        vectors = self.vectors(data, media, [rows[i] for i in sorted(selected)])
        items = ((i, k, x) for i, (k, x) in enumerate(vectors) if i in selected)
        from itertools import islice
        while batch := list(islice(items, 256)):
            self.check()
            X = np.stack([x for _, _, x in batch])
            for (i, kind, x), pred, near in zip(batch, head.predict(X), prev.local_matches(local, X)):
                guesses[i] = kind, pred, near, x
        changes, hints, review = {}, [], []
        errors = {(m["actual"], m["proposed"]) for m in self.report["confusions"][:12]}
        for i, (kind, p, near, x) in guesses.items():
            raw = rows[i]
            old = raw["act"]
            w = self.annotate(data,i) if self.sequence else dict(raw, _neighbors=neighbors(self.t, rows, i))
            votes = {}
            label = p[0] if p else None
            why, route = decide(self.t, w, kind, p, self.report["labels"], old, self.mode)
            hard, weak = evidence(self.t, w, label) if label else ([], [])
            if near and near[0] != label:
                why.append("local_disagreement")
            if w["_neighbors"] and w["_neighbors"] != label:
                why.append("neighbor_disagreement")
            verification = None
            if self.mode in recovery_rules.MODES and not self.preview and old == "unknown":
                self.counts["unknowns"] += 1
                if self.engine and why and not {"local_disagreement","neighbor_disagreement"}.intersection(why):
                    sample = prev.Check(src,"",x,w,old,kind)
                    extra, votes = self.engine.propose(sample,p)
                    if extra:
                        why,route = [],extra
                opposing_depth = self.sequence and label in hybrid.ORAL and votes.get("depth",label)!=label
                if why and opposing_depth:
                    why.insert(0,"depth_disagreement")
                if (why and not opposing_depth and not {"local_disagreement", "neighbor_disagreement"}.intersection(why)
                        and recovery_rules.can_verify(self.t, w, kind, p, self.report["labels"])):
                    self.counts["candidates"] += 1
                    if self.verifier:
                        self.check()
                        verification = (self.verifier.read(data, w, label)
                                        if self.verifier.allowed(label, self.check) else "verification_veto")
                        self.report["verification"][verification] += 1
                        if verification == "verified":
                            why, route = [], "verified"
                    else:
                        verification = "ready_to_verify"
                if not why:
                    if (self.sequence and self.verifier and route!="verified"
                            and recovery_rules.can_verify(self.t,w,kind,p,self.report["labels"])
                            and self.verifier.read(data,w,label,cached_only=True)=="verified"):
                        verification = "verified"
                        self.report["verification_detail"]["also_verified"] += 1
                    self.report["routes"][route] += 1
            if self.preview:
                why = ["suggestion_only"]
            candidate, origin = None, ""
            if not why:
                candidate, origin = label, route
                self.admitted[id(raw)] = label
                changes[visual.bounds(w)] = label
                self.counts["filled" if old == "unknown" else "replaced"] += 1
                self.report["decisions"].append(dict(source=Path(path).name, start=w["start"], end=w["end"],
                    original=old, label=label, reason=route, margin=p[1], **({"votes": votes, "verified": verification=="verified"} if self.sequence else {})))
            elif kind != "missing":
                if near:
                    candidate, origin = near[0], "same video"
                elif p and p[1] >= .08 and p[2] >= .25:
                    candidate, origin = label, "personal classifier" if self.preview else "other videos"
                elif w["_neighbors"] and old == "unknown":
                    candidate, origin = w["_neighbors"], "matching neighbors"
                if candidate == old or candidate in self.t.IGNORE_DEFAULT:
                    candidate = None
            self.counts["scored"] += kind != "missing"
            self.counts["suggestions"] += bool(candidate and why)
            self.report["reasons"][why[0] if why else "included"] += 1
            self.report["blockers"].setdefault(label or "(none)", Counter()).update(why)
            self.report["evidence_counts"].update(hard+weak)
            # Keep export and review explanations independent, including losing proposals.
            hint = dict(start=w["start"], end=w["end"], current=old, candidate=candidate,
                        origin=origin, kind=kind, reason=why[0] if why else "included",
                        accepted=not why, proposed=label, score=p[2] if p else None,
                        margin=p[1] if p else None, blockers=why, evidence=hard+weak,
                        neighbor=w["_neighbors"], local=near[0] if near else None,
                        review_conflict=self.t.inference_conflict(w, candidate) if candidate else None)
            if self.mode in recovery_rules.MODES:
                hint.update(release=self.report["release"], verification=verification, route=route if not why else None)
            if self.sequence:
                hint["votes"] = votes
            hints.append(hint)
            if why and candidate:
                priority = (3 + 2*((old, candidate) in errors or (candidate, old) in errors)
                            + 2*(candidate in self.report["eligible"] and old == "unknown")
                            + int(self.report["support"].get(candidate, 0) < 3)
                            + int(bool(weak)) + int("local_disagreement" in why))
                if self.mode in recovery_rules.MODES and old == "unknown":
                    priority += 8 if "unknown_validation" in why else 4 if verification else 0
                if self.sequence and "depth_disagreement" in why:
                    priority += 6
                review.append((priority, hint))
        self.hints[sid] = hints
        picked = []
        for priority, hint in sorted(review, key=lambda x: -x[0]):
            if all(abs(hint["start"]-s) >= 15 for s in picked):
                picked.append(hint["start"])
                self.report["queue"].append(dict(video=sid, priority=priority, rank=len(picked), **hint))
            if len(picked) == 3:
                break
        return changes


def run(t, cache, memory, emit, extract=None, folder=None, taste=None,
        mode="strict", background=None, verify_args=None):
    import release26
    revision = release26.inputs(t, cache, taste)
    model = Personal26(t, memory, emit, extract, folder, mode, background is not None)
    if mode in ("verify","sequence_verify") and background is None:
        if verify_args is None:
            raise ValueError("Choose a local vision model for verification.")
        model.verifier = recovery_rules.Verifier(t, verify_args, emit, model.counts, model.report.get("verification_detail"))
    if background is not None:
        files = sorted(t.analysis_files(str(cache)).values())
        model.fit(files)
        for path in files:
            model.apply(path, json.loads(Path(path).read_bytes()))
        t.write_json(str(background), dict(stamp=revision[0], videos=model.hints,
                                           preview=True, version=4), separators=(",", ":"))
        return
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        out = Path(tmp)/"candidate.json"
        if model.sequence:
            previous = cache.parent/"motion_library.personal-028.json"
            if previous.is_file():
                out.write_bytes(previous.read_bytes())
        t.build(SimpleNamespace(analyses=[str(cache)], out=str(out), min_confidence=.5,
                                max_motifs=60, ignore=None, taste=taste, summary_url="",
                                summary_model="", model="", api_key="", consensus=True, refiner=model))
        report = model.report
        if model.sequence:
            picked = {(d["source"].removesuffix(".analysis.json"),d["start"],d["end"]):d
                      for d in report["decisions"]}
            for name, hints in model.hints.items():
                for hint in hints:
                    decision = picked.get((name,hint["start"],hint["end"]))
                    if decision:
                        hint["retained"] = bool(decision.get("retained"))
                        hint["verified"] = decision["verified"]
        report["queue"] = sorted(report["queue"], key=lambda q: (-q["priority"], q["rank"], q["video"]))[:12]
        model.check()
        if release26.inputs(t, cache, taste) != revision:
            raise ValueError("Saved inputs changed. Preview again.")
        release26.save_preview(t, cache, report, model.hints, out.read_bytes(), revision,
                               release26.suffix(mode))
    return report
