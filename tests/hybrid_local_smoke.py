"""Optional integration test with installed weights, real FFmpeg, and simulated VLM replies.
Run with the Python inside .hybrid/venv. Uses only machine-generated color test patterns.
"""
from pathlib import Path
from unittest.mock import patch
import argparse
import json
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "trainer"))
import trainer as t

args = argparse.Namespace(hybrid=True, device="cpu", vlm_url="http://localhost:1234/v1",
                          width=640, frames=4, model="mock", labels=None, labels_csv=None,
                          window=3, vlm_notes=False, recheck=True)
t.load_specialist(args)
with tempfile.TemporaryDirectory() as temp:
    args.cache = temp
    vid = Path(temp, "test.mp4")
    script = vid.with_suffix(".funscript")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=640x360:rate=10:duration=7", "-pix_fmt", "yuv420p", str(vid)], check=True)
    points = [{"at": i*500, "pos": 8 if i % 2 else 94} for i in range(13)]
    script.write_text(json.dumps({"actions":points}))

    def reply(args, prompt, frames):
        if "Ordered frames" in prompt:
            return json.dumps({"contacts": ["mouth"] * len(frames), "changed":False,
                               "act":"blowjob", "confidence":.90})
        return json.dumps({"observations":["partial"]*len(frames), "changed":False})

    with patch.object(t, "visual_request", side_effect=reply):
        path = t.analyze(args, str(vid), str(script))
    data = json.loads(Path(path).read_text())
    assert data["complete"] and len(data["windows"]) == 2
    scores = []
    for w in data["windows"]:
        h = w["vlm"]["hybrid"]
        assert h["primary"] == "blowjob" and len(h["votes"]) == 4
        assert len(h["scores"]) == 14 and all(0 <= v <= 1 for v in h["scores"].values())
        scores.append(h["scores"])
    assert scores[0] != scores[1], "Unexpected identical frame scores"
    assert all(row["evidence"] for row in t.review_data(temp, temp, temp, "test")["segments"])
    with patch.object(t, "query_window", side_effect=AssertionError("cache miss")):
        t.analyze(args, str(vid), str(script))
    print("Real classifier, FFmpeg, simulated VLM, review and cache reuse passed.")
