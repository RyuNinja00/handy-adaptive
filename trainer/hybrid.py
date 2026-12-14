"""Hybrid decisions. All thresholds are conservative starting points, not calibrated probabilities."""
from collections import Counter
from statistics import median

ORAL = {"blowjob", "deepthroat"}
RIDING = {"cowgirl", "reverse_cowgirl"}
TARGETS = RIDING | {"doggy", "intercourse"}
FAMILIES = {"bj": ORAL | {"oral_manual"}, "cowgirl": RIDING | {"seated", "intercourse"},
            "doggy": {"doggy", "prone", "intercourse"}, "side": {"spooning", "intercourse"},
            "standing": {"standing", "intercourse"}, "missionary": {"missionary", "intercourse"},
            "handjob": {"handjob", "oral_manual"}, "titjob": {"titjob"}, "footjob": {"footjob"},
            "not_sex": {"other"}}
KNOWN = set().union(*FAMILIES.values())
POSES = {"astride_toward": "cowgirl", "astride_away": "reverse_cowgirl", "rear_supported": "doggy",
         "face_down": "prone", "side_by_side": "spooning", "upright_seated": "seated",
         "both_standing": "standing", "front_supine": "missionary"}


def summarize(rows):
    """Abstain on close scores. The head is multilabel. Never force an argmax."""
    votes = []
    for row in rows:
        ranked = sorted(((score, label) for label, score in row.items() if label != "3p"), reverse=True)
        score, label = ranked[0]
        votes.append(label if score >= .70 and score - ranked[1][0] >= .15 else "unclear")
    winner, count = Counter(votes).most_common(1)[0]
    strong = winner if count > len(rows) / 2 and winner in FAMILIES else None
    return {"winner": strong, "votes": votes,
            "scores": {k: round(median(r[k] for r in rows), 3) for k in rows[0]},
            "bj_support": sum(row["bj"] >= .5 for row in rows)}


def depth_samples(points, start, end, n):
    """Find separate low excursions or a sustained low hold inside this exact interval.
    Endpoints may be interpolated by the caller. Time is in milliseconds, normalized position 0 = base.
    """
    low, release = 20, 35
    lo, hi = start * 1000, end * 1000
    pts = [(t, p) for t, p in points if lo <= t <= hi]
    events, current, holds = [], [], []
    low_start = None
    for t, p in pts:
        if p <= low:
            current.append((t, p))
            if low_start is None:
                low_start = t
        else:
            low_start = None
        if p <= low and t - low_start >= 650:
            if holds and holds[-1][0] == low_start:
                holds[-1] = (low_start, t)
            else:
                holds.append((low_start, t))
        if p >= release and current:
            events.append(min(current, key=lambda x: x[1])[0])
            current = []
    if current:
        events.append(min(current, key=lambda x: x[1])[0])
    strong = len(events) >= 2 or bool(holds)
    targets = []
    for a, b in holds:
        targets += [a + (b-a) * f for f in (.25, .50, .75)]
    targets.extend(events)
    targets = sorted(set(targets))

    def spread(items, count):
        if len(items) <= count:
            return items
        return [items[round(i * (len(items)-1) / (count-1))] for i in range(count)]

    if not targets:
        # Check the lowest available positions even when the script uses a reduced range.
        targets = sorted(t for t, _ in sorted(pts, key=lambda x: x[1])[:n])
    chosen = []
    # When multiple low points are available, inspect only those events. Regular return
    # strokes between them would otherwise dilute the very signal we are testing.
    candidates = spread(targets, n)
    if not strong:
        candidates += [lo + (hi-lo)*(i+.25)/n for i in range(n)]
    for t in candidates:
        t = max(lo + 10, min(t, hi - 10))
        if all(abs(t - prior) >= 100 for prior in chosen):
            chosen.append(t)
        if len(chosen) >= n:
            break
    return {"excursions": len(events), "hold": bool(holds), "strong": strong,
            "times": [round(t / 1000, 3) for t in sorted(chosen)]}


def prompt(oral, n):
    if oral:
        task = ("Classify visible oral depth at each sampled instant. Use near_base only when the mouth "
                "visibly reaches the shaft base. Use partial when a clear length remains visible between "
                "the lips and base. Use hidden for occlusion, a cutaway, poor framing or uncertain contact. "
                "Use other ONLY if another activity is clearly visible. Depth changes are expected. "
                "Set changed=true only when a different activity is visible. "
                "A hand, foreshortening or close crop is insufficient evidence. Judge each image independently.")
    else:
        task = ("Classify posture RELATIVE TO THE PARTNER, ignoring camera angle and gaze. "
                "astride_toward = receiving partner seated astride a reclining partner, torso toward their head. "
                "astride_away = same but torso toward their feet. rear_supported = receiving partner supported "
                "on knees or hands, partner behind, no one astride. Distinguish face_down, side_by_side, "
                "upright_seated (both seated), both_standing and front_supine (face-to-face with receiver below). "
                "Use hidden if relative position or orientation cannot be seen and other for different activity.")
    return (task + f' Reply only with JSON containing "observations" (exactly {n} strings in image order using '
            'the tokens above) and "changed" (boolean, true for an action or posture switch). '
            'A change of depth within the same motion is not an action switch.')


def majority(values):
    value, count = Counter(values).most_common(1)[0]
    return value if count > len(values) / 2 and count >= 2 else None


def decide(primary, summary, observations=None, depth=None):
    """Return (label, review reason). A broad head class cannot determine orientation or depth."""
    winner = summary["winner"]
    if primary not in KNOWN or primary == "other":
        return primary, ""
    if winner and primary not in FAMILIES[winner]:
        return "unknown", f"specialist suggests {winner}, vision suggests {primary}"
    if primary == "titjob" and winner != "titjob":
        return "unknown", "specialist did not corroborate chest contact"
    if primary not in ORAL | TARGETS:
        return primary, ""
    if observations is None:
        return None, ""  # request a blind, focused read
    if "other" in observations:
        return "unknown", "different activity in focused frames"
    if primary in ORAL:
        proximal = observations.count("near_base")
        partial = observations.count("partial")
        if proximal >= 2 and not partial:
            if not depth["strong"]:
                return "unknown", "visual depth lacks repeated low points or a sustained low hold"
            if summary["bj_support"] < 2:
                return "unknown", "specialist could not confirm oral contact"
            return "deepthroat", ""
        if proximal:
            return "unknown", "isolated or mixed depth evidence, split or check this interval"
        if partial >= 2 and primary == "blowjob":
            return "blowjob", ""
        return "unknown", "oral depth obscured or disagrees with initial label"
    seen = {i for i in observations if i in POSES}
    if len(seen) > 1:
        return "unknown", "conflicting postures in focused frames"
    label = POSES.get(majority(observations))
    if label is None:
        return "intercourse", "position obscured, broad label only"
    if primary != "intercourse" and label != primary:
        return "unknown", f"posture suggests {label}, initial label was {primary}"
    if winner and label not in FAMILIES[winner]:
        return "unknown", f"specialist suggests {winner}, posture suggests {label}"
    return label, ""
