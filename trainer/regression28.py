"""Offline, allowlisted regression export. Never upload or open media."""
from collections import Counter
from contextlib import closing, redirect_stdout
import io
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

import hybrid
import personal
import specialist
import trainer as t
import visual

LABELS = set(t.BUILTIN_ACTS) | visual.IGNORE | set(t.CONTACTS)
OBS = set(personal.OBS)
REASONS = ("insufficient or conflicting frame evidence", "change", "different activity",
           "conflicting posture", "posture suggests", "invalid", "unavailable",
           "depth", "obscured", "posture", "position", "mixed", "contact")


def numeric(src, keys):
    return {k:src[k] for k in keys if k in src and type(src[k]) in (int,float,bool) and math.isfinite(src[k])}


def tokens(values, allowed):
    return [x if x in allowed else "invalid" for x in values]


def mask(row, aliases):
    def label(value):
        if value in LABELS:
            return value
        return aliases.setdefault(value,"custom_"+str(len(aliases)))

    w = numeric(row,["start","end","confidence"])
    w.update(act=label(row["act"]), source=tokens([row["source"]],{"manual","vlm","none","auto"})[0],
             features=numeric(row.get("features") or {},list(personal.MOTION)+["seconds","velocity","amp_std","pause_frac","trend"]),
             strokes=[[x,y] for x,y in row.get("strokes",[]) if type(x) in (int,float) and type(y) in (int,float)],
             notes="",position="")
    a = row.get("vlm") or {}
    if not a:
        return w
    out = w["vlm"] = numeric(a,["confidence","frame_count","invalid","changed","candidate_confidence"])
    for k in ("act","candidate"):
        if k in a:
            out[k] = label(a[k])
    for k in ("contacts","verification"):
        if k in a:
            out[k] = tokens(a[k] or [],t.CONTACT_SET)
    if "vision_key" in a:
        out["vision_key"] = "saved" if a["vision_key"] else None
    if a.get("personal_route"):
        out["personal_route"] = True
    if a.get("reason"):
        reason = str(a["reason"]).lower()
        out["reason"] = " ".join(k for k in REASONS if k in reason) or "withheld"
    h = a.get("hybrid") or {}
    if h:
        trace = out["hybrid"] = numeric(h,["changed","bj_support","primary_confidence"])
        trace.update(scores=numeric(h.get("scores") or {},hybrid.FAMILIES),
                     winner=h["winner"] if h.get("winner") in hybrid.FAMILIES else None,
                     observations=tokens(h.get("observations") or [],OBS),
                     times=[v for v in h.get("times",[]) if type(v) in (int,float)],
                     depth=numeric(h.get("depth") or {},["strong","hold","excursions"]))
        if h.get("primary"):
            trace["primary"] = label(h["primary"])
        if h.get("depth_reason"):
            trace["depth_reason"] = "withheld"
    if "second_read" in a:
        second = a["second_read"] or {}
        spec = second.get("specialist") or {}
        out["second_read"] = dict(key="saved" if second.get("key")==a.get("vision_key") else "stale",
                                   version=t.CONSENSUS_VERSION if second.get("version")==t.CONSENSUS_VERSION else -1,
                                   times=[x for x in second.get("times",[]) if type(x) in (int,float)],
                                   contacts=tokens(second.get("contacts") or [],t.CONTACT_SET),
                                   specialist=dict(winner=spec["winner"] if spec.get("winner") in hybrid.FAMILIES else None,
                                                   votes=tokens(spec.get("votes") or [],hybrid.FAMILIES)),
                                   **numeric(second,["changed"]))
    return w


def export(cache, destination):
    files = t.analysis_files(str(cache))
    if not files:
        raise ValueError("No analyses to export.")
    stamp = t.analysis_stamp(cache)
    aliases, videos, media, scripts = {}, {}, {}, {}
    with TemporaryDirectory(dir=destination.parent) as tmp:
        folder = Path(tmp)
        memory = visual.Memory(folder,specialist.VERSION)
        with closing(sqlite3.connect((cache/"visual.sqlite3").resolve().as_uri()+"?mode=ro",uri=True)) as db, \
                closing(memory.connect()) as out, out:
            db.execute("BEGIN")
            tables = {k for k, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            out.execute("CREATE TABLE embeddings (version TEXT, media TEXT, a INTEGER, b INTEGER, x BLOB, PRIMARY KEY(version,media,a,b)) WITHOUT ROWID")
            for i,path in enumerate(files.values()):
                data = json.loads(Path(path).read_bytes())
                ident = data.get("visual_id")
                if not ident and "sources" in tables:
                    key = visual.digest([data["video"],data.get("fingerprint"),data.get("trained")])
                    record = db.execute("SELECT media FROM sources WHERE id=?",(key,)).fetchone()
                    ident = record[0] if record else None
                name = videos.setdefault(data["video"],f"video-{i:05}.mp4")
                new = media.setdefault(ident,f"ref-{i:05}") if ident else None
                fp = scripts.setdefault(t.stored_fingerprint(data),f"script-{i:05}")
                rows = [mask(w,aliases) for w in data["windows"]]
                saved = dict(video=name,source_id=f"item-{i:05}",visual_id=new,fingerprint=fp,windows=rows,
                             complete=data.get("complete") is not False, **numeric(data,["window"]))
                (folder/f"item-{i:05}.analysis.json").write_text(json.dumps(saved,separators=(",",":"),allow_nan=False),encoding="utf8")
                bounds = {visual.bounds(w) for w in rows}
                for table,prefix,size in [("features","",visual.BITS//8),("embeddings",personal.SCHEMA,personal.RICH*2)]:
                    if not new or table not in tables:
                        continue
                    version = prefix+memory.version
                    for a,b,x in db.execute(f"SELECT a,b,x FROM {table} WHERE version=? AND media=?",(version,ident)):
                        if (a,b) in bounds and isinstance(x,bytes) and len(x)==size:
                            out.execute(f"INSERT OR IGNORE INTO {table} VALUES(?,?,?,?,?)",(version,new,a,b,x))
        counts = Counter()
        for path in cache.glob("verification-02*/*.json"):
            try:
                a = json.loads(path.read_bytes())["answer"]
                counts[a["act"] if a.get("act") in LABELS else "custom"] += 1
            except (ValueError,KeyError,TypeError,AttributeError):
                counts["unreadable"] += 1
        (folder/"verification-summary.json").write_text(json.dumps(counts),encoding="utf8")
        with ZipFile(folder/"bundle.zip","w",compression=ZIP_DEFLATED,compresslevel=3) as z:
            for path in sorted(folder.glob("*.json"))+[memory.path]:
                z.write(path,"handy_cache/"+path.name)
        if t.analysis_stamp(cache)!=stamp:
            raise ValueError("Saved inputs changed. Close the trainer and try again.")
        os.replace(folder/"bundle.zip",destination)


def replay(cache):
    """Run in an isolated copy, never stage or publish over a real installation."""
    import learning26
    import shutil
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        for src in list(cache.glob("*.analysis.json"))+[cache/"visual.sqlite3"]:
            shutil.copyfile(src,folder/src.name)
        with redirect_stdout(io.StringIO()):
            result = learning26.run(t,folder,visual.Memory(folder,specialist.VERSION),lambda *_:None,mode="sequence")
        audit = result["audit"]
        return dict(checked=result["examples"],unknown_checks=audit["unknowns"],comparison=audit["comparison"],
                    selected=result["counts"]["filled"],kept=sum(v["kept"] for v in result["retention"].values()))


if __name__=="__main__":
    root = Path(__file__).resolve().parents[1]
    if len(sys.argv)==3 and sys.argv[1]=="--test":
        print(json.dumps(replay(Path(sys.argv[2])),indent=2))
    else:
        export(root/"handy_cache",root/"Trainer-test-data.zip")
        print("Saved Trainer-test-data.zip locally. Nothing was uploaded.")
