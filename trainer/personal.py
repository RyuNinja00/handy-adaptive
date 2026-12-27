"""Optional local classifier. Only the private Python worker imports NumPy.
Manual checks are the only targets. No calls to the vision server.
"""

import json
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from types import SimpleNamespace

import adaptive
import hybrid
import numpy as np
import refine
import visual

FAMILIES = sorted(hybrid.FAMILIES)
OBS = sorted(hybrid.POSES) + ["near_base", "partial", "hidden", "other"]
CONTACT = ["hand", "mouth", "both", "pelvic", "between_breasts", "feet", "light"]
MOTION = dict(
    rate=3,
    amp=100,
    center=100,
    top=100,
    bottom=100,
    irregularity=1,
    asym=2,
    pause_frac=1,
    hold_s=3,
    hold_pos=100,
    trend=2,
)
D = visual.BITS
DELTA = 256
RICH = D + DELTA
SCHEMA = "pooled-v1-"


def unit(x):
    return x / max(1e-6, float(np.linalg.norm(x)))


def pool(z):
    """Continuous patch + class representation, and signed movement between halves."""
    if z.shape != (4, D) or not np.isfinite(z).all():
        return None
    x = np.clip(z, -5, 5)
    delta = (x[2:].mean(0) - x[:2].mean(0)).reshape(-1, DELTA).mean(0)
    return np.concatenate((unit(x.mean(0)), 0.20 * unit(delta))).astype("<f2")


def encode(model, frames):
    """Use the installed frozen DINO backbone. Two-frame batches without mirroring."""
    if len(frames) != 4 or not all(frames):
        return None
    torch, vectors = model.torch, []
    with torch.inference_mode():
        for i in (0, 2):
            x = torch.stack([model.transform(f) for f in frames[i : i + 2]]).to(model.device, model.dtype)
            tokens = model.net.forward_features(x)
            patches = tokens[:, model.net.num_prefix_tokens :].mean(1)
            features = torch.cat((tokens[:, 0], patches), -1).float()
            vectors.append(((features - model.mu) / model.sd).cpu().numpy())
    return pool(np.concatenate(vectors))


def rich_features(memory, media, data, targets, read, check, emit, counts):
    """Same identity and exact bounds as visual.Memory, separate versioned table."""
    if not media:
        return {}
    version = SCHEMA + memory.version
    with closing(memory.connect()) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS embeddings (version TEXT, media TEXT, a INTEGER, b INTEGER,"
            " x BLOB, PRIMARY KEY(version,media,a,b)) WITHOUT ROWID"
        )
        found = {}
        for a, b, blob in db.execute(
            "SELECT a,b,x FROM embeddings WHERE version=? AND media=?", (version, media)
        ):
            if len(blob) == 2 * RICH:
                x = np.frombuffer(blob, dtype="<f2")
                if np.isfinite(x).all():
                    found[a, b] = x
        missing = [w for w in targets if visual.bounds(w) not in found]
        if read and missing:
            video = read(data, media)
            if video:
                for i, w in enumerate(missing, 1):
                    check()
                    if i == 1 or i % 5 == 0 or i == len(missing):
                        emit(f"Local embeddings · {i} of {len(missing)} missing intervals in this video")
                    x = video(w)
                    if x is None:
                        counts["frame_failures"] += 1
                        continue
                    a, b = visual.bounds(w)
                    with db:
                        db.execute(
                            "INSERT OR REPLACE INTO embeddings VALUES(?,?,?,?,?)",
                            (version, media, a, b, x.tobytes()),
                        )
                    found[a, b] = x
                    counts["extracted"] += 1
        return found


def boundary(t, w):
    a = w.get("vlm") or {}
    reason = str(a.get("reason", "")).lower()
    return (
        t.provisional(w)
        or a.get("invalid")
        or a.get("changed")
        or "change" in reason
        or "different activity" in reason
        or not w.get("features")
        or w["features"].get("hold")
    )


def evidence(t, w):
    # Never read a corrected category, note or source as an input feature.
    a = {} if t.provisional(w) else w.get("vlm") or {}
    if a.get("invalid") or a.get("personal_route"):
        a = {}
    h = a.get("hybrid") or {}
    votes = [float(h.get("scores", {}).get(k, 0)) for k in FAMILIES]
    for items, vocab in [(a.get("contacts") or [], CONTACT), (h.get("observations") or [], OBS)]:
        votes.extend(items.count(k) / max(1, len(items)) for k in vocab)
    motion = [float((w.get("features") or {}).get(k, 0)) / v for k, v in MOTION.items()]
    return np.clip(np.nan_to_num(np.array(votes + motion, dtype=np.float32)), -2, 2)


def inputs(t, rows, signs, rich):
    """Context uses raw evidence on either side, respecting gaps and recorded cuts."""
    scores = [evidence(t, w) for w in rows]
    for i, w in enumerate(rows):
        key = visual.bounds(w)
        x = np.zeros(RICH, np.float32)
        kind = "missing"
        if key in rich:
            x[:] = rich[key]
            kind = "dense"
        elif key in signs:
            packed = np.frombuffer(signs[key].to_bytes(D // 8, "little"), np.uint8)
            x[:D] = (2.0 * np.unpackbits(packed, bitorder="little") - 1.0) / np.sqrt(D)
            kind = "compact"
        raw = scores[i]
        if kind == "missing" and raw[: -len(MOTION)].any():
            kind = "evidence"
        context = []
        for j in (i - 1, i + 1):
            near = np.zeros_like(raw)
            if (
                0 <= j < len(rows)
                and not boundary(t, w)
                and not boundary(t, rows[j])
                and abs(rows[min(i, j)]["end"] - rows[max(i, j)]["start"]) < 0.02
            ):
                near = scores[j]
            context.append(0.15 * near)
        yield kind, unit(np.concatenate((x, 0.5 * raw[: -len(MOTION)], 0.15 * raw[-len(MOTION) :], *context)))


@dataclass
class Check:
    source: int
    label: str
    x: np.ndarray
    row: dict
    old: str
    kind: str


class Head:
    """Multiclass ridge regression. Equalize long scenes and underrepresented labels."""

    def __init__(self, samples):
        groups = defaultdict(list)
        for s in samples:
            groups[s.source, s.label].append(s)
        # Bound the linear solve even on a large archive. Spread within source/class.
        keys = sorted(groups)
        cap = max(1, 768 // max(1, len(keys)))
        chosen = [
            s for key in keys for s in (visual.spread(groups[key], cap) if cap > 1 else groups[key][:1])
        ]
        self.samples = visual.spread(chosen, 1024)
        self.labels = sorted({s.label for s in self.samples})
        if not self.samples:
            return
        self.X = np.stack([s.x for s in self.samples])
        if len(self.labels) < 2:
            return
        index = {k: i for i, k in enumerate(self.labels)}
        target = np.eye(len(index), dtype=np.float32)[[index[s.label] for s in self.samples]]
        sizes = Counter((s.source, s.label) for s in self.samples)
        sources = Counter(label for _, label in sizes)
        penalty = np.array([sizes[s.source, s.label] * sources[s.label] for s in self.samples], np.float32)
        gram = self.X @ self.X.T
        gram.flat[:: len(gram) + 1] += 0.35 * np.sqrt(penalty / penalty.mean())
        self.weights = self.X.T @ np.linalg.solve(gram, target)

    def predict(self, X):
        if len(self.labels) < 2:
            return [None] * len(X)
        scores = X @ self.weights
        result = []
        for score in scores:
            runner, best = np.argsort(score)[-2:]
            result.append(
                (
                    self.labels[best],
                    round(float(score[best] - score[runner]), 5),
                    round(float(score[best]), 5),
                )
            )
        return result


def local_matches(samples, X):
    """Match exact-source examples for review, including single-category videos."""
    if not samples:
        return [None] * len(X)
    checks = visual.spread(samples, 512)
    similarity = X @ np.stack([s.x for s in checks]).T
    result = []
    for sims in similarity:
        j = int(sims.argmax())
        s = checks[j]
        rival = max((val for val, c in zip(sims, checks) if c.label != s.label), default=0.0)
        result.append((s.label, float(sims[j])) if sims[j] >= 0.80 and sims[j] - rival >= 0.04 else None)
    return result


def trials(samples, check):
    """Predictions out of source. All aliases for a recording stay together."""
    results = []
    sources = sorted({s.source for s in samples})
    for i in range(min(5, len(sources))):
        check()
        held = set(sources[i::5])
        head = Head([s for s in samples if s.source not in held])
        test = [s for s in samples if s.source in held]
        for j in range(0, len(test), 256):
            check()
            batch = test[j : j + 256]
            results.extend(zip(batch, head.predict(np.stack([s.x for s in batch]))))
    return results


def rulebook(t, results):
    """Choose a margin separately per label. Count a mixed 12-second block as a miss."""
    scores = {}
    for label in sorted({s.label for s, _ in results}):
        if label in t.IGNORE_DEFAULT:
            continue
        group = [
            (s, p)
            for s, p in results
            if p
            and p[0] == label
            and p[2] >= 0.35
            and s.kind in ("dense", "compact")
            and not t.inference_conflict(s.row, label)
        ]
        for margin in (0.12, 0.20, 0.30, 0.45, 0.60):
            blocks, pairs = {}, defaultdict(dict)
            for s, p in group:
                if p[1] < margin:
                    continue
                key = s.source, int(s.row["start"] // 12)
                blocks[key] = blocks.get(key, True) and s.label == label
                if s.old and s.old not in ("unknown", label):
                    pair = pairs[s.old]
                    pair[key] = pair.get(key, True) and s.label == label
            n, hits = len(blocks), sum(blocks.values())
            by_video = defaultdict(list)
            for (src, _), good in blocks.items():
                by_video[src].append(good)
            eligible = (
                n >= 10
                and sum(len(v) >= 2 for v in by_video.values()) >= 2
                and hits / n >= 0.95
                and all(sum(v) / len(v) >= 0.9 for v in by_video.values())
            )
            replace = sorted(
                old
                for old, b in pairs.items()
                if eligible and len(b) >= 5 and len({k[0] for k in b}) >= 2 and all(b.values())
            )
            if margin == 0.12 or eligible:
                scores[label] = dict(
                    blocks=n,
                    hits=hits,
                    sources=len(by_video),
                    margin=margin,
                    eligible=eligible,
                    replace=bool(replace),
                    replace_from=replace,
                )
            if eligible:
                break
    return scores


def reason(t, w, kind, p, rules, old):
    if kind == "missing":
        return "no_visual_features"
    if not p:
        return "need_other_source_or_second_label"
    label, gap, top = p
    if label in t.IGNORE_DEFAULT:
        return "non_motion_prediction"
    conflict = t.inference_conflict(w, label)
    if conflict:
        return conflict
    if kind == "evidence":
        return "no_frame_descriptor"
    if (
        w["end"] - w["start"] < 2
        or not w.get("features")
        or w["features"].get("hold")
        or not t.features(w.get("strokes", []), w["start"] * 1000, w["end"] * 1000)
    ):
        return "insufficient_motion"
    if old == label:
        return "agrees"
    rule = rules.get(label)
    if not rule or not rule["eligible"]:
        return "needs_validation"
    if gap < rule["margin"] or top < 0.35:
        return "weak_margin"
    if old != "unknown" and old not in rule["replace_from"]:
        return "unvalidated_correction_pair"
    return ""


def evaluate(t, samples, check):
    """Nested audit. Neither coefficients nor cutoffs see the test video."""
    a = dict(
        tested=0,
        changed=0,
        before=0,
        after=0,
        gained=0,
        lost=0,
        unresolved=0,
        accepted_errors=0,
        abstained=0,
        per_label={},
    )
    sources = sorted({s.source for s in samples})
    if len(sources) < 3:
        return a
    for i in range(min(4, len(sources))):
        check()
        held = set(sources[i::4])
        train = [s for s in samples if s.source not in held]
        scores = rulebook(t, trials(train, check))
        head = Head(train)
        test = [s for s in samples if s.source in held and s.old]
        if not test:
            continue
        for s, p in zip(test, head.predict(np.stack([s.x for s in test]))):
            why = reason(t, s.row, s.kind, p, scores, s.old)
            pred = s.old if why else p[0]
            a["tested"] += 1
            a["changed"] += pred != s.old
            a["before"] += s.old == s.label
            a["after"] += pred == s.label
            a["gained"] += pred == s.label and pred != s.old
            a["lost"] += pred != s.label and s.old == s.label
            a["accepted_errors"] += pred != s.label and pred != s.old
            a["unresolved"] += pred == "unknown"
            a["abstained"] += bool(why)
            for label in {pred, s.label} - {"unknown"}:
                m = a["per_label"].setdefault(label, dict(actual=0, predicted=0, correct=0))
                m["actual"] += s.label == label
                m["predicted"] += pred == label
                m["correct"] += pred == s.label == label
    return a


class Personal(refine.Refiner):
    """Build one export, or refresh private suggestions using only cached inputs."""

    def __init__(self, t, memory, emit, extract, training_dir, preview=False):
        super().__init__(t, memory, emit, extract)
        self.preview = preview
        self.training_dir = training_dir
        self.hints = {}
        self.report.update(personal=True, adaptive=True, queue=[], reasons=Counter(), version=3)

    def reader(self, data, media):
        video, status = self.t.resolve_media(data, self.training_dir, self.index)
        if video and not data.get("visual_id") and not data.get("media_signature"):
            if media not in {visual.media_id(video), visual.media_id(video, data["video"])}:
                video, status = None, "changed"
        if not video:
            self.counts["media_" + status] += 1
            return None
        return lambda w: self.extract(video, w)

    def vectors(self, data, media, targets, signs=None):
        if signs is None:
            signs = self.memory.features(media)
        rich = rich_features(
            self.memory,
            media,
            data,
            targets,
            self.reader if self.extract else None,
            self.check,
            self.emit,
            self.counts,
        )
        return inputs(self.t, data["windows"], signs, rich)

    def collect(self, files, limit=128):
        t = self.t
        meta = []
        for path in files:
            self.check()
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            media = self.memory.source(data)
            if not media and self.extract:
                video, status = t.resolve_media(data, self.training_dir, self.index)
                if video:
                    media = self.memory.source(data, register=True, resolved=video)
                else:
                    self.counts["media_" + status] += 1
            meta.append((dict(video=data["video"], fingerprint=t.stored_fingerprint(data)), media))
        identities = {}
        unique = {}
        for path, (_, media), alias in zip(files, meta, refine.groups(meta)):
            self.check()
            src = identities.setdefault(alias, len(identities))
            self.sources[path] = src, media
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            manual = defaultdict(list)
            for i, w in enumerate(data["windows"]):
                if w.get("source") == "manual" and w["act"] not in visual.IGNORE:
                    manual[w["act"]].append(i)
            select = {i for group in manual.values() for i in (visual.spread(group, limit) if limit else group)}
            if not select:
                continue
            rows = data["windows"]
            for i, (kind, x) in enumerate(self.vectors(data, media, [rows[i] for i in sorted(select)])):
                if i not in select:
                    continue
                w = rows[i]
                if kind == "missing":
                    self.counts["missing_checks"] += 1
                    continue
                a = w.get("vlm") or {}
                old = (
                    a.get("act")
                    if (
                        a.get("vision_key")
                        and not a.get("invalid")
                        and not a.get("personal_route")
                        and not t.provisional(w)
                    )
                    else None
                )
                key = src, visual.bounds(w)
                if limit is None:
                    w = self.annotate(data, i)
                sample = Check(src, w["act"], x, w, old, kind)
                prior = unique.setdefault(key, sample)
                if prior and prior.label != sample.label:
                    unique[key] = None
                    self.counts["conflicting_checks"] += 1
        return [s for s in unique.values() if s]

    def fit(self, files):
        t = self.t
        self.samples = samples = self.collect(files)
        self.emit("Training local classifier and testing on separate videos")
        self.full = Head(samples)
        support = defaultdict(set)
        for s in samples:
            support[s.label].add(s.source)
        self.report.update(
            examples=len(samples),
            fitted=len(self.full.samples),
            sources=len({s.source for s in samples}),
            support={k: len(v) for k, v in support.items()},
            features=dict(Counter(s.kind for s in samples)),
        )
        results = trials(samples, self.check) if not self.preview else []
        labels = rulebook(t, results)
        offered = [(s, p) for s, p in results if p and p[1] >= 0.12 and p[2] >= 0.35]
        predicted = Counter(p[0] for _, p in offered)
        correct = Counter(s.label for s, p in offered if p[0] == s.label)
        actual = Counter(s.label for s, _ in results)
        self.report.update(
            proposals={
                label: dict(actual=n, predicted=predicted[label], correct=correct[label])
                for label, n in sorted(actual.items())
            },
            labels=labels,
            eligible=[k for k, r in labels.items() if r["eligible"]],
            tested=len(results),
            offered=len(offered),
            correct=sum(p[0] == s.label for s, p in offered),
        )
        if not self.preview:
            self.emit("Measuring corrections with each test video excluded")
            self.report["audit"] = evaluate(t, samples, self.check)

    def apply(self, path, data):
        self.check()
        src, media = self.sources[path]
        sid = Path(path).name[: -len(".analysis.json")]
        rows = data["windows"]
        selected = [
            i
            for i, w in enumerate(rows)
            if w.get("source") in ("none", "vlm")
            and w["act"] not in ("idle", "other")
            and not (w.get("features") or {}).get("hold")
        ]
        if not selected:
            return {}
        local = [s for s in self.samples if s.source == src]
        head = Head([s for s in self.samples if s.source != src]) if local and not self.preview else self.full
        changes, hints, review = {}, [], []
        signs = self.memory.features(media)
        vectors = self.vectors(data, media, [rows[i] for i in selected], signs)
        selected_set = set(selected)
        items = ((i, k, x) for i, (k, x) in enumerate(vectors) if i in selected_set)

        while batch := list(islice(items, 256)):
            self.check()
            X = np.stack([x for _, _, x in batch])
            external = head.predict(X)
            full = self.full.predict(X) if head is not self.full else external
            near = local_matches(local, X)
            for (i, kind, _), p, own, close in zip(batch, external, full, near):
                w = rows[i]
                old = w["act"]
                why = reason(self.t, w, kind, p, self.report["labels"], old)
                if self.preview:
                    why = "suggestion_only"
                candidate = None
                origin = ""
                if kind != "missing":
                    if close and kind != "evidence":
                        candidate, origin = close[0], "same video"
                    elif own and own[1] >= 0.08 and own[2] >= 0.25:
                        candidate, origin = own[0], "personal classifier"
                    elif p and p[1] >= 0.12 and p[2] >= 0.35:
                        candidate, origin = p[0], "other videos"
                # The learned class must be predicted without this video.
                # Independently retain the earlier two-sided, evidence-verified gap rule.
                if not why and candidate and candidate != p[0]:
                    why = "local_disagreement"
                gap = (
                    adaptive.bridge(self.t, rows, i, signs)
                    if not self.preview and signs and old == "unknown" and w["end"] - w["start"] >= 2
                    else None
                )
                if gap and ((candidate and candidate != gap["label"]) or (not why and p[0] != gap["label"])):
                    why = "local_disagreement"
                elif (
                    gap
                    and why
                    and why != "local_disagreement"
                    and self.t.features(w.get("strokes", []), w["start"] * 1000, w["end"] * 1000)
                ):
                    candidate, origin = gap["label"], gap["reason"]
                    why = ""
                    self.counts["bridged"] += 1
                elif not why:
                    candidate, origin = p[0], "tested on other videos"
                if not why:
                    changes[visual.bounds(w)] = candidate
                    self.counts["filled" if old == "unknown" else "replaced"] += 1
                    self.report["decisions"].append(
                        dict(
                            source=Path(path).name,
                            start=w["start"],
                            end=w["end"],
                            original=old,
                            label=candidate,
                            margin=p[1] if p and not gap else None,
                            reason=origin,
                        )
                    )
                if candidate in self.t.IGNORE_DEFAULT:
                    candidate = None
                if candidate and (conflict := self.t.inference_conflict(w, candidate)):
                    why = conflict
                if candidate == old:
                    candidate = None
                self.counts["scored"] += int(kind != "missing")
                self.counts["suggestions"] += int(bool(candidate and why))
                self.report["reasons"][why or "included"] += 1
                if why and old != "unknown" and not candidate:
                    continue
                hint = dict(
                    start=w["start"],
                    end=w["end"],
                    current=old,
                    candidate=candidate,
                    origin=origin,
                    kind=kind,
                    reason=why or "included",
                    accepted=not why,
                )
                hints.append(hint)
                # Prefer informative disagreements and uncertain decisions. Spread across scenes.
                priority = (
                    5 if candidate and old != "unknown" else 4 if candidate else 3 if p and p[1] < 0.12 else 2
                )
                if candidate and self.report["support"].get(candidate, 0) < 2:
                    priority += 1
                review.append((priority, hint))
        self.hints[sid] = hints
        picked = []
        for priority, hint in sorted(review, key=lambda x: -x[0]):
            if any(abs(hint["start"] - s) < 15 for s in picked):
                continue
            picked.append(hint["start"])
            self.report["queue"].append(dict(video=sid, priority=priority, rank=len(picked), **hint))
            if len(picked) == 3:
                break
        return changes


def run(t, cache, output, memory, emit, extract=None, training_dir=None, taste=None, preview=False):
    model = Personal(t, memory, emit, extract, training_dir, preview)
    stamp = t.analysis_stamp(cache)
    if preview:
        files = sorted(t.analysis_files(str(cache)).values())
        model.fit(files)
        for path in files:
            model.apply(path, json.loads(Path(path).read_text(encoding="utf-8")))
    else:
        t.build(
            SimpleNamespace(
                analyses=[str(cache)],
                out=str(output),
                min_confidence=0.5,
                max_motifs=60,
                ignore=None,
                taste=taste,
                summary_url="",
                summary_model="",
                model="",
                api_key="",
                consensus=True,
                refiner=model,
            )
        )
    report = model.report
    report["queue"] = sorted(report["queue"], key=lambda q: (-q["priority"], q["rank"], q["video"]))[:12]
    if stamp != t.analysis_stamp(cache):
        raise ValueError("Saved labels changed. Run the personal classifier again.")
    private = dict(stamp=stamp, videos=model.hints, examples=report["examples"], preview=preview)
    if not preview:
        t.write_json(str(Path(cache) / "personal.json"), report, indent=1)
    t.write_json(
        str(output if preview else Path(cache) / "personal-review.json"), private, separators=(",", ":")
    )
    return report
