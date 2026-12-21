"""Read-only audits against the v0.23.0 sources. No inference or network."""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
from pathlib import Path
from statistics import median
import json
import math
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "trainer"))
import trainer as t
import refine
import visual

BASE = "052aceaf060ee2091b190b429037e03b3327e23b"
FIXED = (.125, .375, .625, .875)
SHIFT = (.0625, .4375, .5625, .9375)
OFFSETS = (-150, -80, 0, 80, 150)
OPTIONS = tuple((x-1/16, x, x+1/16) for x in FIXED)
PLANS = list(product(*OPTIONS))


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def records(cache):
    files = sorted(cache.glob("*.analysis*.json"))
    if not cache.is_dir() or not files:
        raise ValueError("No analysis files. Select handy_cache, not the video folder.")
    items = []
    for i, path in enumerate(files, 1):
        try:
            if path.is_symlink() or not path.is_file() or path.resolve().parent != cache.resolve():
                raise ValueError
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(data["windows"], list) or not isinstance(data.get("video"), str) or not data["video"]:
                raise ValueError
            for w in data["windows"]:
                if (not isinstance(w["act"], str) or not isinstance(w.get("source"), str)
                        or not math.isfinite(w["start"]) or not math.isfinite(w["end"])
                        or not 0 <= w["start"] < w["end"]):
                    raise ValueError
                for ms, pos in w.get("strokes", []):
                    if not (math.isfinite(ms) and math.isfinite(pos)):
                        raise ValueError
            if not data.get("fingerprint") and t.stored_ext(data):
                data["fingerprint"] = t.stored_fingerprint(data)
            data.setdefault("fingerprint", None)
            items.append((data, data.get("visual_id")))
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as err:
            raise ValueError(f"Unreadable or malformed analysis #{i}. Check a copy and retry.") from err
    groups = refine.groups(items)
    return [(path, data, group) for path, (data, _), group in zip(files, items, groups)]


def span(values):
    return max(values) - min(values)


def schedule(pts, start, end):
    """One sample per quarter. Optimize on the script only, no decoded frames or truth."""
    def trace(f, d):
        return t.pos_at(pts, float(f"{start+(end-start)*f:.2f}") * 1000 + d)
    grid = {(u, d): trace(u, d) for group in OPTIONS for u in group for d in OFFSETS}

    def score(plan, d):
        return span([grid[u, d] for u in plan])

    def objective(plan):
        return (sum(score(plan, d) for d in (-80, 0, 80)), -sum(x != y for x, y in zip(plan, FIXED)))

    best = max(PLANS, key=objective)
    width = span([p for _, p in pts])
    return best, {d: [score(plan, d)/width for plan in (FIXED, FIXED+SHIFT, best)]
                  for d in OFFSETS} if width else {}


def motion(ext, w):
    start, end = w["start"], w["end"]
    if not ext or end-start < 2 or start*1000 < ext[0][0] or end*1000 > ext[-1][0]:
        return None
    first = max(0, bisect_left(ext, start*1000, key=lambda p: p[0])-1)
    last = bisect_right(ext, end*1000, key=lambda p: p[0])+1
    pts = t.motion_points(ext[first:last], start, end)
    return schedule(pts, start, end) if span([p for _, p in pts]) >= 30 else None


def summary(pairs):
    correct = sum(y == p for y, p in pairs)
    gap = sum(p == "unknown" for _, p in pairs)
    n = len(pairs)
    return dict(tested=n, correct=correct, accepted_errors=n-correct-gap, abstained=gap,
                accuracy=round(correct/n, 4) if n else None,
                precision=round(correct/(n-gap), 4) if n > gap else None,
                coverage=round(1-gap/n, 4) if n else None)


def historical(w):
    a = w.get("vlm") or {}
    if (t.provisional(w) or not a.get("vision_key") or a.get("invalid") or a.get("personal_route")
            or not a.get("act") or w["act"] in ("none", "unknown", "idle", "oral_unspecified")):
        return None
    return a["act"] if a.get("confidence", 0) >= .5 else "unknown"


def safe_label(name):
    return name if name in t.BUILTIN_ACTS or name in ("oral_unspecified", "unknown") else "custom"


def inspect_training_cache(cache):
    items = records(cache)
    inventory, conflicts, gaps = Counter(), Counter(), Counter()
    checked_groups, scores, shifts, shortlist = set(), [], defaultdict(list), []
    source_support = defaultdict(set)
    for number, (path, data, group) in enumerate(items, 1):
        ext = t.stored_ext(data)
        inventory["analyses"] += 1
        inventory["incomplete"] += int(not data.get("complete"))
        prior = None
        selected = Counter()
        candidates = []
        for w in data["windows"]:
            inventory["windows"] += 1
            stale = t.provisional(w)
            inventory["provisional"] += int(stale)
            feat = w.get("features") or {}
            if feat.get("pause_frac") == 1 and feat.get("rate", 0) > 0:
                conflicts["full_pause_with_positive_rate"] += 1
            a = w.get("vlm") or {}
            if w["source"] == "manual":
                inventory["checked"] += 1
                checked_groups.add(group)
                label = w["act"]
                if label == "oral_unspecified":
                    inventory["broad_checks"] += 1
                if label not in visual.IGNORE:
                    selected[label] += 1
                    source_support[label].add(group)
                if prior and label == prior["act"] and abs(prior["end"]-w["start"]) <= .01:
                    inventory["adjacent_same_checks"] += 1
                old = historical(w)
                if old:
                    scores.append((label, old))
                    if label != old:
                        gaps[f"{safe_label(old)} -> {safe_label(label)}"] += 1
                prior = w
                continue
            prior = None
            if stale:
                continue
            if w["act"] == "unknown":
                inventory["unresolved"] += 1
                route = t.consensus_route(w)
                if t.consensus_decision(w):
                    conflicts["cached_consensus"] += 1
                elif route and route[2]:
                    conflicts["second_read_recorded" if a.get("second_read") else "pending_second_read"] += 1
                else:
                    conflicts["without_consensus_route"] += 1
                if a.get("reason") == "insufficient or conflicting frame evidence":
                    conflicts["conflicting_evidence"] += 1
                    if len(a.get("contacts") or []) == 4 and len(set(a["contacts"])) == 1:
                        conflicts["four_identical_tokens_in_conflict"] += 1
                if not route:
                    candidates.append((0 if not a.get("invalid") else 1, w["start"], number, path.name))
            if w["source"] == "vlm" and a.get("frame_count") == 4:
                result = motion(ext, w)
                if result:
                    for d, fractions in result[1].items():
                        shifts[d].append(fractions)
        inventory["refinement_candidates_before_media_checks"] += sum(min(96, n) for n in selected.values())
        times = []
        for priority, start, index, filename in sorted(candidates):
            if all(abs(start-s) >= 15 for s in times):
                shortlist.append((len(times), priority, index, start, filename))
                times.append(start)
                if len(times) == 3:
                    break
    for key in ("checked", "unresolved", "broad_checks", "adjacent_same_checks"):
        inventory.setdefault(key, 0)
    inventory.update(checked_groups=len(checked_groups), source_groups=len({g for _, _, g in items}))
    support = Counter()
    for name, groups in source_support.items():
        support[safe_label(name)] += len(groups)
    timing = {}
    for delta, rows in sorted(shifts.items()):
        timing[str(delta)] = {name: dict(n=len(col), median_span_pct=round(100*median(col), 2),
                                        below_half=sum(x < .5 for x in col))
                              for name, col in zip(("fixed4", "fixed8", "guided4"), zip(*rows))}
    report = dict(baseline=BASE, inventory=dict(inventory), issues=dict(conflicts),
                  exact_history=summary(scores), common_disagreements=dict(gaps.most_common(10)),
                  label_group_counts=dict(support.most_common(25)), timing=timing)
    return report, sorted(shortlist)[:12]


def preservation():
    results = {}
    for check in ("tests/preservation.py", "scripts/package-release.py"):
        args = [sys.executable, "-I", "-B", check]
        if check.startswith("scripts"):
            args.append("--check")
        run = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=90)
        results[check] = "passed" if not run.returncode else "failed"
    return results


def pct(n):
    return "unavailable" if n is None else f"{n:.1%}"


def markdown(r):
    i, h = r["inventory"], r["exact_history"]
    lines = ["# Handy Adaptive research | v0.23.0", "", "Reference commit " + BASE, "",
             "## Saved evidence", ""]
    for k, v in i.items():
        lines.append(f"- {k.replace('_',' ')} = {v}")
    lines += ["", "Adjacent checks are review opportunities, never proof that a label can be removed.",
              "Broad labels remain saved. The current visual learner omits them. Candidate counts precede feature lookup.",
              "", "## Prior machine answers compared with checks", "",
              f"Scored {h['tested']}, correct {h['correct']}, accepted errors {h['accepted_errors']}, abstentions {h['abstained']}.",
              f"Exact accuracy {pct(h['accuracy'])}, precision when decided {pct(h['precision'])}, coverage {pct(h['coverage'])}.",
              "This is selected historical evidence. It is not a fresh, independent test.",
              "Stale, invalid, personal-route and unkeyed answers and broad-only targets are excluded."]
    if not h["tested"]:
        lines.append("No comparable predictions. Keep the checks. Fresh inference needs verified original media.")
    if i["checked_groups"] < 4:
        lines.append("Fewer than four checked source groups. The adaptive nested audit cannot run yet.")
    for title, key in (("Evidence and verification opportunities", "issues"),
                       ("Common historical disagreements", "common_disagreements"),
                       ("Visual training source counts per label before feature lookup", "label_group_counts")):
        lines += ["", "## "+title, ""]
        lines.extend(f"- {k.replace('_',' ')} = {v}" for k,v in r[key].items())
        if not r[key]:
            lines.append("No entries.")
    lines += ["", "Custom categories are pooled as custom. Their source counts can overlap.",
              "The issues can overlap. Pending second reads need fresh frames, and may still abstain.",
              "", "## Planned motion sampling", "",
              "Median percentage of script range sampled. This measures timing only. No video was decoded.",
              "Rows require nonprovisional four-frame predictions, at least two seconds and 30 position units.",
              "Fixed 8 combines two schedules on every eligible row. Guided 4 optimizes at -80, 0 and +80 ms.",
              "", "| Offset ms | Rows | Fixed 4 | Fixed 8 | Guided 4 | Below half, fixed to guided |",
              "|---:|---:|---:|---:|---:|---:|"]
    for d, row in sorted(r["timing"].items(), key=lambda kv:int(kv[0])):
        a,b,c = (row[k] for k in ("fixed4","fixed8","guided4"))
        lines.append(f"| {d} | {a['n']} | {a['median_span_pct']} | {b['median_span_pct']} | "
                     f"{c['median_span_pct']} | {a['below_half']} to {c['below_half']} |")
    if not r["timing"]:
        lines.append("\nNo eligible intervals for the timing test.")
    lines += ["", "## Offline verification", ""]
    lines.extend(f"- {k} = {v}" for k, v in r.get("verification", {}).items())
    if not r.get("verification"):
        lines.append("Not run in this session.")
    return "\n".join(lines) + "\n"

