"""Local staging and publication. The desktop process needs only the standard library."""
import hashlib
import json
import os
from pathlib import Path
import tempfile


def suffix(mode):
    if mode in ("sequence","sequence_verify"):
        return "028"
    return "027" if mode in ("validated", "verify") else "026"


def active(cache):
    for version in ("028", "027", "026"):
        if (cache / ("active-" + version)).is_file():
            return version
    return None


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inputs(t, cache, taste):
    result = [t.analysis_stamp(cache)]
    for path in [cache / "acts.json", Path(taste) if taste else None]:
        result.append(digest(path.read_bytes()) if path and path.is_file() else None)
    return result


def save_preview(t, cache, report, hints, library, revision, version="026"):
    # Report last, so a partial staging write cannot pass the publish checks.
    report.update(stamp=revision[0], inputs=revision, digest=digest(library), staged=True)
    name = cache / f"preview-{version}.library"
    tmp = name.with_suffix(".tmp")
    tmp.write_bytes(library)
    os.replace(tmp, name)
    t.write_json(str(cache/f"personal-review-{version}.json"),
                 dict(stamp=report["stamp"], videos=hints, preview=True, version=4),
                 separators=(",", ":"))
    t.write_json(str(cache/f"personal-{version}.json"), report, indent=1)


def publish(t, cache, destination, taste, expected, version="026"):
    report = json.loads((cache/f"personal-{version}.json").read_bytes())
    library = (cache/f"preview-{version}.library").read_bytes()
    if (suffix(report.get("mode")) != version or not report.get("staged") or digest(library) != expected or report["digest"] != expected
            or inputs(t, cache, taste) != report["inputs"]):
        raise ValueError("Preview has changed. Preview again before saving.")
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        ready = Path(tmp)/"library"
        ready.write_bytes(library)
        if destination.is_file():
            old = Path(tmp)/"old"
            old.write_bytes(destination.read_bytes())
            os.replace(old, str(destination)+".previous")
        os.replace(ready, destination)
    report["staged"] = False
    t.write_json(str(cache/f"personal-{version}.json"), report, indent=1)
    return report
