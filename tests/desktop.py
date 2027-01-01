"""Exercise the local trainer in Chromium. The default uses a simulated specialist and local vision server."""
import http.server
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from zipfile import ZipFile
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
REAL = "--real" in sys.argv
KEY = "test-only-key"


class Vision(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_json(self, value):
        data = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Authorization") != "Bearer " + KEY:
            return self.send_error(401)
        self.send_json({"data": [{"id": "embedding"}, {"id": "local-vision"}]})

    def do_POST(self):
        assert self.headers.get("Authorization") == "Bearer " + KEY
        content = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["messages"][-1]["content"]
        if "connection test" in content[0]["text"]:
            reply = dict(ok=True)
        else:
            time.sleep(1.1)  # let the UI poll the in-flight interval
            reply = dict(act="blowjob", contacts=["mouth"]*(len(content)-1), changed=False, confidence=.94)
        self.send_json(dict(choices=[dict(message=dict(content=json.dumps(reply)))]))


def check_page(package, videos, url):
    with sync_playwright() as browser:
        b = browser.chromium.launch()
        p = b.new_page(viewport={"width": 1220, "height": 960})
        p.set_default_timeout(360000 if REAL else 15000)
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(url)
        p.wait_for_selector("#auth:visible")
        assert p.is_disabled("#train")
        assert p.request.post(url.split("#")[0], data={"action": "repair"}).status == 403
        p.fill("#folder", str(videos/"missing"))
        p.click("#checkFolder")
        p.wait_for_selector("#folderResult.warning")
        p.fill("#folder", str(videos))
        p.click("#checkFolder")
        p.wait_for_selector("#folderResult.ok")
        assert p.is_disabled("#train")
        assert not (package/"handy_cache").exists()
        p.fill("#key", KEY)
        p.click("#retry")
        p.wait_for_function("document.querySelector('#model').value==='local-vision'")
        assert p.input_value("#window") == "3"
        if REAL:
            assert p.inner_text("#train") == "Install & train"
        p.fill("#folder", str(videos / "missing"))
        p.click("#train")
        p.wait_for_selector("#message.warning")
        assert "folder" in p.inner_text("#message")
        assert not (package/"handy_cache").exists()
        p.fill("#folder", str(videos))
        p.click("#train")
        p.wait_for_selector("#videoDetail:visible")
        assert "Video 1 of 1" in p.inner_text("#message")
        assert "/ 2 intervals" in p.inner_text("#intervals")
        p.wait_for_function("['done','error'].includes(state.state) && !state.busy && !pending")
        assert "Finished 1" in p.inner_text("#message"), p.inner_text("#message")
        data = json.loads((package/"handy_cache"/"fixture.analysis.json").read_text())
        assert data["window"] == 3 and [w["act"] for w in data["windows"]] == ["unknown", "unknown"]
        assert KEY not in (package/".hybrid"/"preferences.json").read_text()
        with p.context.expect_page() as popup:
            p.click("#review")
        tab = popup.value
        tab.wait_for_selector("#nUnknown")
        assert "2 unknown" in tab.inner_text("#nUnknown")
        tab.check("#quick")
        assert tab.is_disabled("#checkall")
        assert tab.locator("#rows .row").count() == 1
        tab.check("#unknownOnly")
        assert not tab.is_checked("#quick")
        assert tab.is_disabled("#checkall")
        assert not tab.locator("#rows").get_by_text("model 0%", exact=True).count()
        tab.select_option("select[data-act='0']", "doggy")
        tab.click("#save")
        tab.wait_for_function("document.querySelector('#status').textContent.includes('Saved')")
        assert "1 example" in tab.inner_text("#learned")
        if not REAL:
            tab.check("#teach")
            tab.wait_for_selector("button[data-use='1']")
            assert "Use doggy" in tab.inner_text("button[data-use='1']")
        tab.close()
        p.click("#resolve summary")
        p.wait_for_function("document.querySelector('#savedVideo').value==='fixture'")
        assert "1 unknown" in p.inner_text("#savedVideo")
        assert p.is_disabled("#recover")
        if not REAL:
            p.click("#retryUnknown")
            p.wait_for_function("['done','error'].includes(state.state) && !state.busy && !pending")
            assert "of 1 retried" in p.inner_text("#message"), p.inner_text("#message")
            # Test filter navigation in the shipped window with both old and new recoveries.
            fixture = package/"handy_cache"/"fixture.analysis.json"
            original = fixture.read_bytes()
            retry = json.loads(original)
            retry["last_retry"] = "new"
            many = []
            for i in range(168):
                w = json.loads(json.dumps(retry["windows"][1]))
                w.update(start=i*3,end=i*3+3,act="unknown",source="vlm")
                w["vlm"].update(act="unknown",invalid=False,vision_key="key",retry_model="test")
                w["vlm"].pop("hybrid",None)
                if i%2==0 and i<124:
                    w.update(act="handjob",confidence=.9)
                    w["vlm"].update(act="handjob",confidence=.9)
                    if i>=2:
                        w["recovered_batch"]="new"
                many.append(w)
            retry.update(windows=many,video="missing.mp4")
            fixture.write_text(json.dumps(retry))
            with p.context.expect_page() as popup:
                p.click("#reviewRetry")
            tab=popup.value
            tab.wait_for_selector("#rows .row")
            assert tab.input_value("#focus")=="latest"
            assert tab.locator("#rows .row").count()==61
            tab.select_option("#focus","recovered")
            assert tab.locator("#rows .row").count()==62 and tab.is_disabled("#checkall")
            tab.click("#next")
            assert tab.locator(".row.current").get_attribute("data-i")=="2"
            tab.click("#prev")
            assert tab.locator(".row.current").get_attribute("data-i")=="0"
            tab.check("#unknownOnly")
            assert tab.input_value("#focus")==""
            tab.close()
            fixture.write_bytes(original)
            now = json.loads((package/"handy_cache"/"fixture.analysis.json").read_text())
            assert now["windows"][0]["act"] == "doggy" and "retry_key" in now["windows"][1]
        p.reload()
        p.wait_for_selector("#auth:visible")
        assert p.input_value("#folder") == str(videos)
        if not REAL:
            # Simulate an earlier installation on disk. Backfill works without LM Studio auth.
            file = package/"handy_cache"/"fixture.analysis.json"
            old = json.loads(file.read_text())
            old.pop("visual_id")
            file.write_text(json.dumps(old))
            import sqlite3
            with sqlite3.connect(package/"handy_cache"/"visual.sqlite3") as con:
                con.execute("DELETE FROM features")
            con.close()
            with p.context.expect_page() as popup:
                p.click("#review")
            tab = popup.value
            tab.wait_for_selector("select[data-act='0']")
            tab.fill("input[data-notes='0']", "checked")
            tab.click("#save")
            tab.wait_for_function("document.querySelector('#status').textContent.includes('Saved')")
            tab.close()
            old = json.loads(file.read_text())
            p.reload()
            p.wait_for_selector("#auth:visible")
            p.click("#learn")
            p.wait_for_function("!state.busy && !pending && state.message.includes('Learned from 1')")
            assert json.loads(file.read_text()) == old
        p.click("#build")
        p.wait_for_function("state.state==='built' && !state.busy")
        p.wait_for_selector("#path:visible")
        assert "doggy" in json.loads((package/"motion_library.json").read_text())["acts"]
        assert "Marinara" in p.inner_text("#message")
        assert not p.is_checked("#consensus")
        before = (package/"motion_library.json").read_bytes()
        p.check("#consensus")
        p.click("#build")
        p.wait_for_function("!state.busy && !pending && state.output.endsWith('motion_library.consensus.json')")
        assert (package/"motion_library.json").read_bytes() == before
        assert "doggy" in json.loads((package/"motion_library.consensus.json").read_text())["acts"]
        cache_before = (package/"handy_cache"/"fixture.analysis.json").read_bytes()
        p.click("#refine")
        p.wait_for_function("!state.busy && !pending && (state.state==='error'||state.output.endsWith('motion_library.refined.json'))")
        assert p.is_visible("#report"), p.inner_text("#message")
        assert "doggy" in json.loads((package/"motion_library.refined.json").read_text())["acts"]
        assert (package/"handy_cache"/"fixture.analysis.json").read_bytes()==cache_before
        assert (package/"motion_library.json").read_bytes()==before
        assert "No cross-video rules qualified" in p.inner_text("#coverage")
        refined=(package/"motion_library.refined.json").read_bytes()
        p.check("#adaptive")
        p.click("#refine")
        p.wait_for_function("!state.busy && !pending && (state.state==='error'||state.output.endsWith('motion_library.adaptive.json'))")
        assert p.is_visible("#audit"),p.inner_text("#message")
        assert (package/"motion_library.refined.json").read_bytes()==refined
        assert (package/"handy_cache"/"fixture.analysis.json").read_bytes()==cache_before
        assert (package/"motion_library.adaptive.json").exists()
        if not REAL and importlib.util.find_spec("numpy"):
            p.click("#personal")
            p.wait_for_function("!state.busy && !pending && (state.state==='error'||state.output.endsWith('motion_library.personal.json'))")
            assert "Personal library ready" in p.inner_text("#message"),p.inner_text("#message")
            assert (package/"handy_cache"/"fixture.analysis.json").read_bytes()==cache_before
            output=package/"motion_library.personal.json"
            before_save=output.read_bytes()
            with p.context.expect_page() as popup:
                p.click("#review")
            tab=popup.value
            tab.wait_for_selector("select[data-act='0']")
            tab.select_option("select[data-act='0']","handjob")
            tab.click("#save")
            tab.wait_for_selector("#refreshLearning:visible")
            tab.click("#refreshLearning")
            tab.wait_for_function("document.querySelector('#status').textContent.includes('Suggestions refreshed')")
            assert output.read_bytes()==before_save
            assert json.loads((package/"handy_cache"/"personal-review.json").read_text())["preview"]
            tab.close()
            p.select_option("#policy","supported")
            p.click("#stage26")
            p.wait_for_function("!state.busy && !pending && (state.state==='error'||state.refinement?.staged)")
            assert "Preview ready" in p.inner_text("#message"),p.inner_text("#message")
            assert p.is_visible("#paired")
            assert not (package/"motion_library.personal-026.json").exists()
            assert output.read_bytes()==before_save
            p.select_option("#policy","strict")
            assert p.is_disabled("#publish26")
            p.select_option("#policy","supported")
            p.click("#publish26")
            p.wait_for_function("!state.busy && !pending && (state.state==='error'||state.output.endsWith('motion_library.personal-026.json'))")
            assert "Saved motion_library.personal-026.json" in p.inner_text("#message"),p.inner_text("#message")
            assert output.read_bytes()==before_save
            assert (package/"motion_library.personal-026.json").read_bytes()==(package/"handy_cache/preview-026.library").read_bytes()
            assert p.is_disabled("#publish26")
            old=(package/"motion_library.personal-026.json").read_bytes()
            for policy in ("validated","verify","sequence","sequence_verify"):
                ver = "028" if policy.startswith("sequence") else "027"
                if policy.endswith("verify"):
                    p.fill("#key",KEY)
                    p.click("#retry")
                    p.wait_for_function("document.querySelector('#model').value==='local-vision'")
                p.select_option("#policy",policy)
                p.click("#stage26")
                p.wait_for_function("!state.busy && !pending && (state.state==='error'||state.refinement?.staged)")
                assert "Preview ready" in p.inner_text("#message"),p.inner_text("#message")
                assert p.is_visible("#recoverySummary")
                assert f"Save 0.{ver[1:]} library" in p.inner_text("#publish26")
                p.click("#publish26")
                p.wait_for_function("!state.busy && !pending && (state.state==='error'||!state.refinement?.staged)")
                assert f"Saved motion_library.personal-{ver}.json" in p.inner_text("#message"),p.inner_text("#message")
                assert (package/"motion_library.personal-026.json").read_bytes()==old
                assert (package/f"motion_library.personal-{ver}.json").read_bytes()==(package/f"handy_cache/preview-{ver}.library").read_bytes()
        p.set_viewport_size(dict(width=375, height=760))
        assert p.evaluate("document.body.scrollWidth <= window.innerWidth")
        assert not errors, errors
        p.click("#quit")
        p.wait_for_selector("text=Trainer closed")
        b.close()


with tempfile.TemporaryDirectory() as tmp, http.server.ThreadingHTTPServer(("127.0.0.1", 0), Vision) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    work = Path(tmp)/"Trainer space [sample]"
    with ZipFile(ROOT/"dist"/"handy-adaptive-trainer.zip") as z:
        z.extractall(work)
    package = work/"Handy Trainer"
    # Set a random loopback port for this process only. Keep test input out of real servers.
    entry = package/"trainer"/"desktop.py"
    entry.write_text(entry.read_text(encoding="utf-8").replace("127.0.0.1:1234", "127.0.0.1:" + str(server.server_port)), encoding="utf-8")
    home = package/".hybrid"
    home.mkdir()
    (home/"device.txt").write_text("cpu")
    if REAL:
        (home/"device.txt").unlink()
    else:
        (package/"trainer"/"specialist.py").write_text("""
FILES = {}
VERSION = "fixture"
class Classifier:
    version = "fixture-cpu"
    descriptor = 12345678
    def __init__(self,device): pass
    def score(self, frames):
        return [{"bj":0.01,"not_sex":0.99} for frame in frames]
""")
        (home/"venv"/"bin").mkdir(parents=True)
        (home/"venv"/"bin"/"python").symlink_to(sys.executable)
    videos = work/"test videos"
    videos.mkdir()
    v = videos/"fixture.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=320x180:rate=10:duration=7", "-pix_fmt", "yuv420p", v], check=True)
    v.with_suffix(".funscript").write_text(json.dumps({"actions":[{"at":i*500, "pos":6 if i%2 else 82} for i in range(13)]}))
    env = dict(os.environ, BROWSER="true", VLM_API_KEY="", PYTHONUTF8="1")
    with subprocess.Popen([sys.executable, "-u", entry], cwd=package, env=env, stdout=subprocess.PIPE,
                          text=True, encoding="utf-8") as proc:
        try:
            for line in proc.stdout:
                if line.startswith("http://"):
                    check_page(package, videos, line.strip())
                    break
            else:
                raise RuntimeError("Trainer did not start")
            assert proc.wait(timeout=8) == 0
        finally:
            if proc.poll() is None:
                proc.terminate()
    server.shutdown()
    print("PASS desktop launcher, auth retry, model choice, folder recovery, training, review, offline build and exit.")
