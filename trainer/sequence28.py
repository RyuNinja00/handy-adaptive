"""Optional local sequence model. Only explicit checks supply training targets."""
from collections import Counter, defaultdict
import math

import numpy as np

import hybrid
import personal
import recovery27

MODES = ("sequence", "sequence_verify")
POSE = set(hybrid.POSES.values())


def span(data):
    # A reduced-range script must still have substantial travel. Never amplify jitter.
    positions = [p for w in data["windows"] for _, p in w.get("strokes", []) if 0 <= p <= 100]
    if len(positions) >= 24:
        lo, hi = map(float, np.percentile(positions, [5, 95]))
        if hi-lo >= 45:
            return lo, hi
    return 0., 100.


def usable(t, w):
    a = w.get("vlm") or {}
    return (a.get("vision_key") and not a.get("personal_route") and not personal.boundary(t, w)
            and not (a.get("hybrid") or {}).get("changed"))


def context(t, rows, i):
    """Decode the center of a seven-window sequence. No user labels or previous fills."""
    if not usable(t, rows[i]):
        return ()
    votes = []
    for step in (-1, 1):
        last = i
        for distance in range(1, 4):
            j = i + step*distance
            if (not 0 <= j < len(rows) or not usable(t, rows[j])
                    or abs(rows[min(j,last)]["end"]-rows[max(j,last)]["start"]) > .02):
                break
            last = j
            a = rows[j]["vlm"]
            h = a.get("hybrid") or {}
            label = a.get("act")
            if label not in t.CONTACTS or (a.get("confidence") or 0) < .8 or t.inference_conflict(rows[j], label):
                label = None
            winner = h.get("winner")
            if label or winner in hybrid.FAMILIES:
                votes.append((step, distance, label, winner))
    return tuple(votes)


def temporal(w, target):
    # A category-specific vote takes priority over a compatible family.
    # Require evidence on both sides. Decay support with distance from the center.
    sides = Counter()
    for side, d, label, family in w.get("_context", ()):
        if label:
            match = label == target
        else:
            match = target in hybrid.FAMILIES.get(family, ())
        if d == 1 and not match:
            return -1
        sides[side] += (1 if match else -1) / d
    return int(min(sides[-1], sides[1]) >= .8 and sum(sides.values()) >= 2.4)


def depth_features(w):
    a = w.get("vlm") or {}
    h = a.get("hybrid") or {}
    obs = h.get("observations") or []
    low, high = w.get("_span", (0., 100.))
    pts = [(x,y) for x,y in w.get("strokes", []) if w["start"]*1000 <= x <= w["end"]*1000]
    rel = [(x, max(0., min(100., 100*(y-low)/(high-low)))) for x,y in pts]
    absolute, adjusted = [hybrid.depth_samples(p,w["start"],w["end"],4) for p in (pts,rel)]
    v = [1., min((p for _,p in pts), default=100)/100, min((p for _,p in rel), default=100)/100]
    for stream, profile in ((pts,absolute),(rel,adjusted)):
        v.extend((min(5,profile["excursions"])/5, float(profile["hold"]), float(profile["strong"]),
                  sum(p <= 20 for _,p in stream)/max(1,len(stream))))
    v.extend(obs.count(k)/max(1,len(obs)) for k in ("near_base","partial","hidden"))
    f = w.get("features") or {}
    v.extend((float(f.get("amp",0))/100, float(f.get("rate",0))/3,
              float(f.get("center",0))/100, float(h.get("bj_support",0))/4))
    return np.asarray(v), absolute["strong"] or adjusted["strong"]


class Depth:
    """Regularized two-class fit with equal total influence per class and recording."""
    def __init__(self, samples):
        keep = [s for s in samples if s.label in hybrid.ORAL and s.row.get("strokes")]
        self.weights = None
        counts = Counter((s.source,s.label) for s in keep)
        sizes = Counter(label for src,label in counts)
        if any(sizes[k] < 2 for k in hybrid.ORAL):
            return
        X = np.stack([depth_features(s.row)[0] for s in keep])
        y = np.array([1 if s.label == "deepthroat" else -1 for s in keep])
        weight = np.asarray([1/(counts[s.source,s.label]*sizes[s.label]) for s in keep])
        self.weights = np.linalg.solve(X.T @ (X*weight[:,None]) + .025*np.eye(X.shape[1]), X.T @ (weight*y))

    def predict(self, w):
        if self.weights is None:
            return None
        x, strong = depth_features(w)
        score = float(x @ self.weights)
        obs = ((w.get("vlm") or {}).get("hybrid") or {}).get("observations") or []
        if (not math.isfinite(score) or abs(score) < .30
                or (score > 0 and not strong and obs.count("near_base") < 2)):
            return None
        return "deepthroat" if score > 0 else "blowjob"


class Anchors:
    """Only distant, manually checked visual exemplars from this exact video."""
    def __init__(self, samples):
        grouped = defaultdict(list)
        self.table = {}
        for s in samples:
            if s.kind == "dense":
                grouped[s.source, s.row["_video"]].append(s)
        for k, group in grouped.items():
            self.table[k] = group, np.stack([personal.unit(s.x[:personal.D]) for s in group])

    def match(self, src, w, x):
        pair = self.table.get((src,w["_video"]))
        if pair is None:
            return None
        group, matrix = pair
        scores = matrix @ personal.unit(x[:personal.D])
        # Hold out the entire target block plus a 6 s guard on either side.
        lo = int(w["start"]//12)*12
        hi = max(lo+12, w["end"])
        candidates = [(float(v), s.label, int(s.row["start"]//12)) for s,v in zip(group,scores)
                      if (s.row["end"] <= lo-6 or s.row["start"] >= hi+6) and v >= .70]
        if not candidates:
            return None
        best, label, _ = max(candidates)
        if best < .83 or any(v > best-.06 and k != label for v,k,_ in candidates):
            return None
        return label if len({b for v,k,b in candidates if k == label and v >= .8}) >= 2 else None


def channels(s, p, depth, anchors):
    if not p or s.kind != "dense":
        return {}
    w = s.row
    a = w.get("vlm") or {}
    h = a.get("hybrid") or {}
    label = p[0]
    time = temporal(w, label)
    votes = {"visual": label if p[1] >= .20 and p[2] >= .45 else None,
             "sequence": label if time > 0 else None,
             "local": anchors.match(s.source,w,s.x),
             "specialist": label if label in hybrid.FAMILIES.get(h.get("winner"), ()) else None,
             "initial": a.get("candidate") if a.get("act")=="unknown" else a.get("act"),
             "depth": depth.predict(w) if label in hybrid.ORAL else None}
    return {k:v for k,v in votes.items() if v and isinstance(v,str) and v!="unknown"}


def weight_table(rows):
    # One vote per 12-second block. Shrink tiny samples towards 50% reliability.
    groups = defaultdict(dict)
    for s,p,votes in rows:
        for channel, label in votes.items():
            blocks = groups[channel,label]
            key = (s.source, int(s.row["start"]//12))
            blocks[key] = blocks.get(key,True) and s.label == label
    table = defaultdict(dict)
    for (channel,label), blocks in groups.items():
        n, hits = len(blocks), sum(blocks.values())
        table[label][channel] = dict(hits=hits, blocks=n, weight=round((hits+3)/(n+6),4))
    return dict(table)


def inconsistent_pose(t, s, p, votes, weights):
    """A rejected first pass can contradict *itself*. Require a confirmed family,
    independent visual classification and either distant anchors or a sequence.
    No override of a focused observation, second read or matching contact read.
    """
    w = s.row
    a = w["vlm"]
    h = a.get("hybrid") or {}
    label, gap, top = p
    candidate = a.get("candidate")
    if (label not in POSE or a.get("act") != "unknown" or a.get("invalid") is not False
            or a.get("reason") != "insufficient or conflicting frame evidence"
            or not a.get("vision_key") or a.get("frame_count") != 4
            or a.get("second_read") is not None or a.get("verification") is not None
            or h.get("observations") or h.get("times") or h.get("depth_reason")
            or h.get("primary") != "unknown" or candidate not in t.CONTACTS
            or w.get("_neighbors") not in (None,label) or not 2 <= w["end"]-w["start"] <= 5
            or not t.features(w.get("strokes", []), w["start"]*1000, w["end"]*1000)
            or not math.isfinite(gap) or not math.isfinite(top) or gap < .32 or top < .55):
        return None
    c = t.read_contacts(a,4)
    if not c or t.supports(c,t.CONTACTS[candidate]) or set(c)=={"unclear"}:
        return None
    same = votes.get("local")==label
    if not same and (label in hybrid.RIDING or not votes.get("sequence")):
        return None
    factors = weights.get(label,{})
    keys = ("visual","specialist","sequence","local")
    strength = sum(factors.get(k,{}).get("weight",.5) for k in keys if votes.get(k)==label)
    if strength < 2.35 or factors.get("visual",{}).get("blocks",0)<4:
        return None
    return "same_video" if same else "sequence"


def qualify(t, s, p, votes, weights):
    """Strict agreement in the current window plus evidence away from the target."""
    if not p or s.old != "unknown" or not votes.get("visual"):
        return None
    label,gap,top = p
    w = s.row
    if (label not in POSE | hybrid.ORAL | {"handjob","footjob"} or not usable(t,w)
            or temporal(w,label)<0
            or votes.get("local",label) != label or not votes.get("specialist")):
        return None
    a = w["vlm"]
    if not recovery27.clean(t,w,s.kind,p):
        return inconsistent_pose(t,s,p,votes,weights)
    if not t.supports(a["contacts"], t.CONTACTS[label]):
        return None
    h = a["hybrid"]
    obs = h.get("observations",[])
    same = votes.get("local") == label
    if label in hybrid.ORAL:
        if (votes.get("depth") != label or type(h.get("bj_support")) is not int
                or h["bj_support"] < 2):
            return None
        wanted = "near_base" if label == "deepthroat" else "partial"
        if obs.count(wanted)<2:
            return None
        # Require a full excursion even in a reduced-range script.
        if label == "deepthroat" and not depth_features(w)[1]:
            return None
    if label in hybrid.RIDING and not (same or votes.get("initial")==label or
                                      any(hybrid.POSES.get(o)==label for o in obs)):
        return None
    if not same and not votes.get("sequence"):
        return None
    # A smoothed precision is evidence strength, not a probability of correctness.
    factors = weights.get(label,{})
    strength = sum(factors.get(k,{}).get("weight",.5) for k,v in votes.items() if v==label)
    if strength < 2.15 or gap < .25 or top < .5:
        return None
    return "depth" if label in hybrid.ORAL else "same_video" if same else "sequence"


class Engine:
    def __init__(self, t, results):
        self.t = t
        samples = [s for s,p in results]
        self.depth = Depth(samples)
        self.anchors = Anchors(samples)
        # Use only predictions on withheld sources to calibrate. Exclude that
        # fold from the depth fit AND from its reliability estimates.
        self.fold = {src:i%5 for i,src in enumerate(sorted({s.source for s in samples}))}
        self.depths = {i:Depth([s for s in samples if self.fold[s.source]!=i]) for i in set(self.fold.values())}
        rows = [(s,p,channels(s,p,self.model(s.source),self.anchors)) for s,p in results]
        self.weights = weight_table(rows)
        tables = {i:weight_table([r for r in rows if self.fold[r[0].source]!=i]) for i in self.depths}
        stats = defaultdict(dict)
        coverage = defaultdict(lambda:defaultdict(set))
        for s,p,votes in rows:
            route = qualify(t,s,p,votes,tables[self.fold[s.source]])
            if route:
                group = stats[route]
                coverage[route][p[0]].add(s.source)
                key = (s.source,int(s.row["start"]//12))
                group[key] = group.get(key,True) and s.label == p[0]
        self.rules = {}
        for route in ("sequence","same_video","depth"):
            blocks = stats[route]
            sources = len({k[0] for k in blocks})
            self.rules[route] = dict(blocks=len(blocks), hits=sum(blocks.values()), sources=sources,
                                     labels=sorted(k for k,v in coverage[route].items() if len(v)>=2),
                                     eligible=len(blocks)>=10 and sources>=2 and all(blocks.values())
                                     and any(len(v)>=2 for v in coverage[route].values()))

    def model(self, source):
        return self.depths.get(self.fold.get(source),self.depth)

    def propose(self, s, p, anchors=None):
        votes = channels(s,p,self.model(s.source),anchors or self.anchors)
        route = qualify(self.t,s,p,votes,self.weights)
        if route and self.rules[route]["eligible"] and p[0] in self.rules[route]["labels"]:
            return route, votes
        return None, votes


def retain(chosen, recovered, cap, ratings, finishers, previous, confirmed=()):
    """Reserve up to a fifth of the regular slots. Never evict a favorite."""
    kept = {m["id"]: m for m in chosen}
    def liked(mid):
        return ratings.get(mid,0) > .2 or finishers.get(mid,0) > 0

    def distance(m, n):
        return sum(((m[k]-n[k])/v)**2 for k,v in (("rate",3),("amp",100),("center",100)))

    available = {m["id"]:m for m in recovered if ratings.get(m["id"],0)>=-.3 or liked(m["id"])}
    source = lambda mid: mid.rsplit("@",1)[0]
    target = min(len(available), math.ceil(cap/5))
    # Rebalance by recording and then maximize novelty of motion among the survivors.
    priority_ids = set(confirmed).intersection(available)
    while (len(kept.keys() & available.keys()) < target
           or len(kept.keys() & priority_ids) < min(target,len(priority_ids))):
        counts = Counter(source(i) for i in kept if i in available)
        if len(kept) >= cap:
            drop = [i for i in kept if not liked(i) and i not in priority_ids
                    and (i not in available or len(kept.keys() & available.keys()) >= target)]
            if not drop:
                break
            total = Counter(map(source,kept))
            victim = max(drop,key=lambda i:(i in available,i not in previous,total[source(i)],i))
            del kept[victim]
        def priority(mid):
            novelty = min((distance(available[mid],n) for n in kept.values()),default=1)
            return mid in priority_ids,-counts[source(mid)],novelty,mid
        key = max(available.keys()-kept.keys(),key=priority)
        kept[key] = available[key]
    return list(kept.values())


def finalize(report):
    for decision in report["decisions"]:
        stats = report["retention"].setdefault(decision["label"],dict(selected=0, usable=0, kept=0))
        stats["selected"] += 1
        ids = decision.get("phrases",[])
        stats["usable"] += int(bool(ids))
        stats["kept"] += int(decision.get("retained",False))
