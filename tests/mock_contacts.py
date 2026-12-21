"""Realistic response shape for synthetic trainer HTTP fixtures."""
def evidence(request, act):
    kind = {"blowjob": "mouth", "handjob": "hand", "doggy": "pelvic"}.get(act, "other")
    count = sum(c["type"] == "image_url" for c in request["messages"][-1]["content"])
    return {"contacts": [kind] * count, "changed": False}
