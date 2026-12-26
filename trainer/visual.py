"""Local, rebuildable visual memory for the desktop trainer. No model imports or network calls."""
from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3

BITS = 2048
LIMIT = 24  # spread training examples across each label and video
LEGACY_LIMIT = 8
SIMPLE = {"handjob", "footjob"}
IGNORE = {"", "unknown", "idle", "none", "oral_unspecified"}
MASK = (1 << BITS) - 1


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:24]


def media_id(video, original=None):
    st = os.stat(video)
    return digest([os.path.normcase(os.path.abspath(original or video)), st.st_size, st.st_mtime_ns])


def bounds(w):
    return (round(w["start"]*100), round(w["end"]*100))


def spread(seq, limit):
    if len(seq) <= limit:
        return seq
    return [seq[round(i * (len(seq)-1)/(limit-1))] for i in range(limit)]


def prototype(values):
    """Bipolar linear head. Sign of the mean gives the weight, exact ties get weight zero.
    A bit-sliced counter sums all 2048 coordinates at once.
    """
    planes = []
    for x in values:
        for i, plane in enumerate(planes):
            planes[i], x = plane ^ x, plane & x
            if not x:
                break
        else:
            planes.append(x)
    above, equal = 0, MASK
    for i in reversed(range(len(planes))):
        if (len(values)//2) & (1 << i):
            equal &= planes[i]
        else:
            above |= equal & planes[i]
            equal &= ~planes[i]
    return above, MASK if len(values) % 2 else MASK ^ equal


class Head:
    """Supervised class prototypes plus nearest checked examples for retrieval."""
    def __init__(self, samples):
        groups = defaultdict(list)
        for video, act, x, _ in samples:
            groups[act].append((video, x))
        self.support = {act: len({v for v, _ in group}) for act, group in groups.items()}
        self.groups = {act: spread(group, 256) for act, group in groups.items()}
        self.weights = {act: prototype([x for _, x in group]) for act, group in groups.items()}

    def predict(self, x):
        if x is None or not self.weights:
            return {}
        ranked = []
        for act, (weight, mask) in self.weights.items():
            # Normalized dot product on non-tied features, mapped to [0,1].
            k = mask.bit_count()
            score = 1 - ((x ^ weight) & mask).bit_count()/k if k >= BITS//4 else .5
            nearest = 1 - min((x ^ y).bit_count() for _, y in self.groups[act])/BITS
            ranked.append((.5*(score+nearest), act, nearest, score))
        ranked.sort(reverse=True)
        best, act, nearest, score = ranked[0]
        gap = best - ranked[1][0] if len(ranked)>1 else 0
        # A single class can suggest a very close match but never route automatically.
        suggest = nearest >= .70 and score >= .60 and (gap >= .02 or len(ranked)==1 and nearest >= .82)
        support = self.support[act]
        strong = nearest >= .80 and score >= .70 and gap >= .06 and support >= 2
        return dict(label=act if suggest else "", similarity=round(nearest, 3),
                    strong=strong, margin=round(gap, 3), novel=nearest < .65)


def evaluate(samples):
    """Hold out every interval of the test script. Metrics include abstentions and unseen classes."""
    by_video = defaultdict(list)
    for item in samples:
        by_video[item[0]].append(item)
    tested = correct = offered = baseline = paired = paired_correct = 0
    totals, hits, sources = Counter(), Counter(), defaultdict(set)
    # Bound work on Save for large libraries. Never split a source across folds.
    folds = min(12, len(by_video))
    videos = sorted(by_video)
    for index in range(folds):
        held = set(videos[index::folds])
        head = Head([r for r in samples if r[0] not in held])
        if len(head.groups) < 2:
            continue
        rows = [r for r in samples if r[0] in held]
        for video, true, x, old in spread(rows, 96):
            pred = head.predict(x)
            label = pred["label"]
            tested += 1
            offered += bool(label)
            correct += label == true
            if old:
                paired += 1
                baseline += old == true
                paired_correct += label == true
            if pred["strong"] and label in SIMPLE:
                totals[label] += 1
                hits[label] += label == true
                sources[label].add(video)
    eligible = sorted(a for a, n in totals.items()
                      if n >= 30 and len(sources[a]) >= 3 and hits[a]/n >= .97)
    return dict(examples=len(samples), videos=len(by_video), labels=dict(Counter(r[1] for r in samples)),
                tested=tested, correct=correct, offered=offered, paired=paired,
                baseline=baseline, paired_correct=paired_correct, eligible=eligible)


class Memory:
    def __init__(self, cache, version):
        self.cache = Path(cache)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.path = self.cache / "visual.sqlite3"
        self.version = "sign1-" + version
        with closing(self.connect()) as db:
            db.execute("CREATE TABLE IF NOT EXISTS features (version TEXT, media TEXT, a INTEGER, b INTEGER, "
                       "x BLOB, PRIMARY KEY(version,media,a,b)) WITHOUT ROWID")
            db.execute("CREATE TABLE IF NOT EXISTS sources (id TEXT PRIMARY KEY, media TEXT)")
        self.samples = []
        self.report = {}
        self.head = Head([])

    def connect(self):
        return sqlite3.connect(str(self.path), timeout=5)

    def store(self, media, start, end, x):
        if x is None:
            return
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO features VALUES(?,?,?,?,?)",
                       (self.version, media, round(start*100), round(end*100), x.to_bytes(BITS//8, "little")))

    def features(self, media):
        if not media:
            return {}
        with closing(self.connect()) as db:
            return {(a,b): int.from_bytes(x,"little") for a,b,x in db.execute(
                "SELECT a,b,x FROM features WHERE version=? AND media=?", (self.version,media))
                if len(x)==BITS//8}

    def source(self, data, register=False, resolved=None):
        if data.get("visual_id"):
            return data["visual_id"]
        video = data.get("video", "")
        key = digest([video, data.get("fingerprint"), data.get("trained")])
        with closing(self.connect()) as db, db:
            row = db.execute("SELECT media FROM sources WHERE id=?", (key,)).fetchone()
            if row:
                return row[0]
            if register and (resolved or video):
                try:
                    media = media_id(resolved or video)
                except OSError:
                    return None
                db.execute("INSERT OR IGNORE INTO sources VALUES(?,?)", (key, media))
                return media

    def fit(self, analyses, extract=None, resolver=None):
        # Always rebuild from current manual rows. Removing a check removes its training vote.
        samples, missing, seen = [], 0, set()
        records = []
        self.sources = {}
        for data in analyses:
            rows = defaultdict(list)
            for w in data.get("windows", []):
                if w.get("source") == "manual" and w.get("act") and w["act"] not in IGNORE:
                    rows[w["act"]].append(w)
            if not rows:
                continue
            media = self.source(data)
            features = self.features(media)
            original = data.get("video", "")
            group = data.get("fingerprint") or digest(os.path.normcase(original))
            limit = LIMIT if data.get("visual_id") else LEGACY_LIMIT
            # No SMB directory scan or file open when all selected descriptors are cached.
            video = ""
            if extract and any(bounds(w) not in features for ws in rows.values() for w in spread(ws, limit)):
                try:
                    video = (resolver(data) if resolver else original) or ""
                    if video and not media:
                        media = self.source(data, register=True, resolved=video)
                        features = self.features(media)
                    if video and not resolver and media_id(video) != media:
                        video = ""
                    if video and resolver and not data.get("visual_id") and not data.get("media_signature"):
                        if media not in (media_id(video), media_id(video, original)):
                            video = ""
                except OSError:
                    video = ""
            if media:
                group = self.sources.setdefault(media, group)
            for act, ws in rows.items():
                # Spread old examples across the video. A split needs its own exact feature.
                for w in spread(ws, limit):
                    key = bounds(w)
                    if (group, key) in seen:
                        continue
                    seen.add((group,key))
                    records.append((video, media, group, act, w, features.get(key)))
        total = sum(r[-1] is None and bool(r[0]) for r in records)
        i = 0
        for video, media, group, act, w, x in records:
            if x is None and extract and video and media:
                i += 1
                x = extract(video, w, i, total)
                if x is not None:
                    self.store(media, w["start"], w["end"], x)
            if x is None:
                missing += 1
                continue
            answer = w.get("vlm") or {}
            stale = "vision_key" in answer and answer["vision_key"] is None
            old = answer.get("act") if not stale and not answer.get("personal_route") else None
            samples.append((group, act, x, old))
        self.samples = samples
        self.head = Head(samples)
        self.report = dict(evaluate(samples), missing=missing)
        self.revision = digest([self.version, samples]) if samples else ""
        return self.report

    def for_video(self, group, media):
        # The fast path must never use examples from the video being analyzed.
        self.external = Head([r for r in self.samples if r[0] not in (group, self.sources.get(media))])

    def shortcut(self, x, summary):
        if not self.report.get("eligible"):
            return None
        pred = self.external.predict(x)
        label = pred.get("label")
        if (pred.get("strong") and label in SIMPLE and label in self.report["eligible"]
                and summary["winner"] == label and summary["scores"].get(label,0) >= .90
                and all(v == label for v in summary["votes"])):
            return dict(act=label, confidence=.7, notes="", position="", who_moves="",
                        personal_route=True, personal=pred, reason="")
        return None
