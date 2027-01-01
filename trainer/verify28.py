"""Diagnostics and a single blind retry for incomplete local verification."""
import hybrid


def incomplete(answer):
    if not answer:
        return "missing_frames"
    if answer.get("invalid"):
        return {"invalid JSON or label": "invalid_json_or_label",
                "invalid confidence": "invalid_confidence",
                "missing or invalid frame evidence": "invalid_contacts",
                "focused sample unavailable": "missing_focused_frames",
                "invalid focused observations": "invalid_focus"}.get(answer.get("reason"), "invalid_read")
    if answer.get("frame_count") != 4:
        return "short_read"
    return None


def diagnose(t, w, answer, label):
    failure = incomplete(answer)
    if failure:
        return failure
    reason = str(answer.get("reason") or "").lower()
    if answer.get("changed") or "change" in reason or "different activity" in reason:
        return "activity_change"
    if "depth" in reason:
        return "depth_disagreement"
    if "posture" in reason:
        return "pose_disagreement"
    if answer.get("act") == "unknown":
        return "unresolved_contact"
    if answer.get("act") != label:
        return "different_label"
    if not t.supports(t.read_contacts(answer,4), t.CONTACTS[label]):
        return "contact_mismatch"
    h = answer.get("hybrid") or {}
    if not isinstance(h,dict) or not isinstance(h.get("winner"),str) or label not in hybrid.FAMILIES.get(h["winner"],()):
        return "specialist_mismatch"
    return t.inference_conflict(dict(w,vlm=answer),label) or "low_confidence"


def retry(t, args, video, w):
    """Four new offsets at smaller width. Neither the proposed nor checked label is supplied."""
    start, end = w["start"], w["end"]
    def check():
        if t.STOP.check():
            raise t.StopRequested()
    check()
    width = min(args.width,512)
    times = [start + (end-start)*x for x in (.09,.41,.59,.91)]
    frames = t.grab_many(video,times,width)
    check()
    if len(frames)!=4 or not all(frames):
        return None
    scores = args.specialist.score(frames)
    check()
    try:
        result = t.stoppable(t.vlm_query,args,frames,start,end,w["features"],list(args.acts))
        result.update(frame_count=4,width=width)
        if result.get("invalid"):
            return result
        if result.get("act") == "titjob":
            if result["confidence"] < .8:
                return t.abstain(result,"below confirmation threshold")
            second = t.grab_many(video,[start+(end-start)*x for x in (.14,.36,.64,.86)],width)
            check()
            if len(second)!=4 or not all(second):
                return None
            result["verification"] = t.stoppable(t.verify_contact,args,second)
            if not t.supports(result["verification"],"between_breasts"):
                return t.abstain(result,"second sample did not confirm contact")
        return t.refine(args,video,start,end,frames,width,result,scores)
    except t.VLMError as exc:
        if exc.status not in (400,413):
            raise
        return None
