"""Unknown-only export rules. No inferred result is ever written into a training row."""
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import hybrid

MODES = ("validated", "verify", "sequence", "sequence_verify")


def clean(t, w, kind, p, fresh=False):
    """Same predicate for the recorded *original* answer during replay and export."""
    a = w.get("vlm") or {}
    if not p or kind != "dense" or not a.get("vision_key") or a.get("act") != "unknown":
        return False
    label, gap, score = p
    if (label not in t.CONTACTS or not math.isfinite(gap)
            or not math.isfinite(score) or gap < .20 or score < .45
            or a.get("personal_route") or a.get("invalid") is not False or a.get("changed")
            or not 2 <= w["end"]-w["start"] <= 5 or not w.get("features")
            or w["features"].get("hold") or not t.features(w.get("strokes", []), w["start"]*1000, w["end"]*1000)):
        return False
    reason = a.get("reason")
    h = a.get("hybrid") or {}
    if (not isinstance(reason, str) or not reason or not isinstance(h, dict)
            or h.get("depth_reason") or h.get("changed")
            or any(term in reason.lower() for term in ("change", "different activity", "conflicting posture",
                                                       "posture suggests", "invalid", "unavailable"))):
        return False
    winner = h.get("winner")
    if winner is not None and not isinstance(winner, str):
        return False
    if winner is not None and label not in hybrid.FAMILIES.get(winner, set()):
        return False
    contact = t.CONTACTS[label]
    if label == "titjob":
        verification = a.get("verification") or []
        if not isinstance(verification, list) or any(v not in (contact, "unclear") for v in verification):
            return False
        if not fresh and not t.supports(verification, contact):
            return False
    c = t.read_contacts(a, a.get("frame_count"))
    if not 2 <= len(c) <= 4 or contact not in c or not set(c) <= {contact, "unclear"}:
        return False
    if w.get("_neighbors") and w["_neighbors"] != label:
        return False
    second = a.get("second_read")
    if second is not None:
        if (not isinstance(second, dict) or second.get("changed") is not False
                or second.get("key") != a["vision_key"] or second.get("times") != t.second_times(w)
                or second.get("version") != t.CONSENSUS_VERSION or not t.read_contacts(second, 4)
                or not set(second["contacts"]) <= {contact, "unclear"}):
            return False
        if not isinstance(second.get("specialist"), dict):
            return False
        other = second["specialist"].get("winner")
        if other and (not isinstance(other, str) or label not in hybrid.FAMILIES.get(other, set())):
            return False
    obs, times = h.get("observations", []), h.get("times", [])
    if (not isinstance(obs, list) or not isinstance(times, list) or len(times) != len(obs)
            or any(type(v) not in (float, int) or not w["start"] <= v <= w["end"] for v in times)
            or len(set(times)) != len(times) or not all(isinstance(o, str) for o in obs)):
        return False
    if label in hybrid.ORAL:
        wanted = "near_base" if label == "deepthroat" else "partial"
        # A dominant observation with one minority frame is eligible for
        # another blind read only. The offline rule never accepts a mixed view.
        dominant = (fresh and set(obs) <= {"hidden", "near_base", "partial"}
                    and obs.count(wanted) >= 2 and obs.count(wanted) > len(obs)/2)
        if not dominant and not set(obs) <= {"hidden", wanted}:
            return False
    elif any(o != "hidden" and hybrid.POSES.get(o) != label for o in obs):
        return False
    return True


def supported(t, w, kind, p):
    """One pre-specified test. No search over cutoffs on a small pool of corrections."""
    if not clean(t, w, kind, p):
        return False
    label, gap, score = p
    a = w["vlm"]
    h = a.get("hybrid") or {}
    if (gap < .30 or score < .55 or label not in hybrid.FAMILIES.get(h.get("winner"), set())
            or a["contacts"].count(t.CONTACTS[label]) < 2):
        return False
    obs = h.get("observations", [])
    if label in hybrid.ORAL:
        if len(obs) < 2 or type(h.get("bj_support")) is not int or h["bj_support"] < 2:
            return False
        if label == "deepthroat":
            # Require direct visual evidence AND repeated low excursions / sustained low hold.
            return ("near_base" in obs and isinstance(h.get("depth"), dict) and h["depth"].get("strong") is True
                    and hybrid.depth_samples(w["strokes"], w["start"], w["end"], 4)["strong"])
        return obs.count("partial") >= 2
    if label in hybrid.POSES.values():
        return len(obs) >= 2 and any(hybrid.POSES.get(o) == label for o in obs)
    return a.get("candidate") == label


def calibrate(t, results, rules):
    """Only reviewed, previously unknown windows. A mixed block is a miss."""
    blocks = defaultdict(dict)
    for s, p in results:
        if s.old == "unknown" and supported(t, s.row, s.kind, p):
            slot = s.source, int(s.row["start"] // 12)
            table = blocks[p[0]]
            table[slot] = table.get(slot, True) and p[0] == s.label
    for label, rule in rules.items():
        table = blocks[label]
        by_source = Counter(src for src, _ in table)
        rule["validated"] = dict(blocks=len(table), hits=sum(table.values()), sources=len(by_source),
            eligible=len(table) >= 10 and all(table.values()) and sum(n >= 2 for n in by_source.values()) >= 2)


def fresh_ok(t, w, answer, label):
    """A fresh blind read must stand on its own under the original full verification rules."""
    if (not isinstance(answer, dict) or answer.get("act") != label or answer.get("invalid") or answer.get("changed")
            or answer.get("personal_route") or answer.get("frame_count") != 4
            or type(answer.get("confidence")) not in (float, int) or not .75 <= answer["confidence"] <= 1
            or not t.supports(t.read_contacts(answer, 4), t.CONTACTS[label])):
        return False
    h = answer.get("hybrid") or {}
    if not isinstance(h, dict) or not isinstance(h.get("winner"), str) or label not in hybrid.FAMILIES.get(h["winner"], set()):
        return False
    if label in hybrid.ORAL | set(hybrid.POSES.values()):
        if (not isinstance(h.get("observations"), list) or not isinstance(h.get("times"), list)
                or not all(isinstance(o, str) for o in h["observations"])
                or not all(type(x) in (int, float) and w["start"] <= x <= w["end"] for x in h["times"])):
            return False
    return not t.inference_conflict(dict(w, vlm=answer), label)


def can_verify(t, w, kind, p, rules):
    if not p or not clean(t, w, kind, p, fresh=True):
        return False
    rule = rules.get(p[0], {})
    return rule.get("eligible", False) and p[1] >= rule["margin"]


class Verifier:
    """Optional local, blind second look. Persist completed reads separately for stop/resume."""
    def __init__(self, t, args, emit, counts, detail=None):
        self.t, self.args, self.emit, self.counts = t, args, emit, counts
        self.detail = detail
        self.folder = Path(args.cache) / ("verification-028" if detail is not None else "verification-027")
        self.folder.mkdir(exist_ok=True)
        args.acts, _ = t.load_acts(args.cache)
        args.hints, args.retry_unknown, args.shortcut = {}, True, False
        self.data, self.index = None, {}

    def prepare(self, results, rules, sources, decide, report):
        # Sample without consulting the target. Keep aliases and nearby
        # intervals together. Never put a user's checked label in a prompt.
        self.guard = report["verification_checks"] = {}
        self.pool = defaultdict(dict)
        self.sources = sources
        for sample, p in results:
            if (getattr(self,"engine",None) and p and p[0] in hybrid.ORAL
                    and self.engine.model(sample.source).predict(sample.row) not in (None,p[0])):
                continue
            if (sample.old == "unknown" and can_verify(self.t, sample.row, sample.kind, p, rules)
                    and decide(self.t, sample.row, sample.kind, p, rules, sample.old, "validated")[0]):
                self.pool[p[0]].setdefault((sample.source, int(sample.row["start"]//12)), sample)

    def allowed(self, label, check):
        if label not in self.guard:
            stats = self.guard[label] = dict(tested=0, correct=0, errors=0, unavailable=0)
            grouped = defaultdict(list)
            for (src, _), sample in self.pool[label].items():
                grouped[src].append(sample)
            # Round robin across distinct recordings before reusing a source.
            rows = sorted((i, src, item) for src, seq in grouped.items() for i, item in enumerate(seq))
            todo = defaultdict(list)
            for _, src, sample in rows[:12]:
                todo[src].append(sample)
            if todo:
                self.emit("Checking blind verification against prior reviews · "+label)
            for path, (src, _) in self.sources.items():
                if src not in todo:
                    continue
                check()
                data = json.loads(Path(path).read_bytes())
                for sample in list(todo[src]):
                    if (data["video"] != sample.row["_video"]
                            or self.t.stored_fingerprint(data) != sample.row["_recording"]):
                        continue
                    check()
                    todo[src] = [x for x in todo[src] if x is not sample]
                    result = self.read(data, sample.row, label)
                    if result in ("verified", "not_confirmed"):
                        stats["tested"] += 1
                        if result == "verified":
                            stats["correct" if sample.label == label else "errors"] += 1
                    else:
                        stats["unavailable"] += 1
                if not todo[src]:
                    del todo[src]
            stats["unavailable"] += sum(map(len, todo.values()))
        return not self.guard[label]["errors"]

    def read(self, data, w, label, cached_only=False):
        t, args = self.t, self.args
        if self.data is not data:
            self.data = data
            self.video, self.status = t.resolve_media(data, args.training, self.index)
            if not (data.get("visual_id") or data.get("media_signature")):
                self.video, self.status = None, "unverified"
            if self.video:
                if not getattr(args, "specialist", None):
                    t.load_specialist(args)
                args.window = data.get("window", 3)
                self.key = t.vision_key(args, self.video)
                self.points = t.stored_ext(data)
        if not self.video:
            self.counts["media_"+self.status] += 1
            return "media_"+self.status
        if len(self.points) < 2:
            return "missing_motion"
        start, end = w["start"], w["end"]
        args.motion_points = t.motion_points(self.points, start, end)
        identity = [1, self.key, self.video, start, end, args.motion_points, args.no_system]
        key = hashlib.sha256(json.dumps(identity, default=str).encode()).hexdigest()
        path = self.folder/(key+".json")
        prior = self.folder.parent/"verification-027"/path.name
        if self.detail is not None and not path.exists() and prior.is_file():
            read_path = prior
        else:
            read_path = path
        try:
            record = json.loads(read_path.read_bytes())
            answer = record["answer"] if record["id"] == key else None
            if not isinstance(answer, dict) or answer.get("vision_key") != self.key:
                answer = None
        except (OSError, ValueError, TypeError, KeyError):
            answer = None
        if self.detail is not None:
            import verify28
            if verify28.incomplete(answer):
                answer = None
        if answer is None:
            if cached_only:
                return "no_cached_read"
            self.counts["fresh_reads"] += 1
            self.emit(f"Verifying unknown {self.counts['fresh_reads']} in LM Studio · {t.fmt_time(start)}")
            args.vlm_level = 0
            answer = t.query_window(args, self.video, start, end, w.get("features"), list(args.acts))
            if self.detail is not None and verify28.incomplete(answer):
                self.detail["first_"+verify28.incomplete(answer)] += 1
                # A coherent negative or changed activity is final, even at a lower frame count.
                if not answer or (not answer.get("changed") and (answer.get("invalid")
                                  or answer.get("act")==label and answer.get("frame_count")!=4)):
                    self.detail["retry_attempts"] += 1
                    answer = verify28.retry(t,args,self.video,w)
                    if not verify28.incomplete(answer):
                        self.detail["retry_complete"] += 1
                if verify28.incomplete(answer):
                    self.detail[verify28.incomplete(answer)] += 1
            if not answer or answer.get("invalid") or answer.get("frame_count") != 4:
                return "read_incomplete"
            answer.update(vision_key=self.key)
            t.write_json(str(path), dict(id=key, answer=answer))
        else:
            self.counts["reused_reads"] += 1
        if fresh_ok(t, w, answer, label):
            return "verified"
        if self.detail is not None:
            self.detail[verify28.diagnose(t,w,answer,label)] += 1
        return "not_confirmed"
