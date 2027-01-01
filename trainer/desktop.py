"""Local trainer desktop launcher. The parent has no third-party dependencies."""
import argparse
import contextlib
import http.client
import json
import os
import re
from pathlib import Path
import secrets
import sqlite3
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser

import hybrid_setup as setup
import release26
import specialist
import trainer as t
import visual


ROOT, HOME = setup.ROOT, setup.HOME
CACHE, OUT = ROOT / "handy_cache", ROOT / "motion_library.json"
PREFS = HOME / "preferences.json"
URL = "http://127.0.0.1:1234/v1"


def new_memory():
    return visual.Memory(CACHE, specialist.VERSION)


class LocalOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("LM Studio redirected the request. Check the server on port 1234.")


open_local = urllib.request.build_opener(urllib.request.ProxyHandler({}), LocalOnly()).open


def models(key):
    try:
        names = t.list_models(URL, key, opener=open_local)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            return dict(auth=True, error="Enter your LM Studio API key and click Retry.")
        return dict(error=f"LM Studio returned HTTP {exc.code}. Check the server on port 1234.")
    except (OSError, ValueError, AttributeError, http.client.HTTPException):
        return dict(error="Open LM Studio, load a vision model and start the server under Developer on port 1234. Then click Retry.")
    choices = [m for m in names if isinstance(m, str) and "embed" not in m.lower()]
    return dict(models=choices) if choices else dict(error="Load a vision model in LM Studio, then click Retry.")


def ffmpeg():
    # The control page runs outside the venv, including during first-time setup.
    base = setup.PY.parents[1]
    paths = ("Lib/site-packages", "lib/python*/site-packages")
    for path in paths:
        for exe in base.glob(path + "/imageio_ffmpeg/binaries/ffmpeg-*"):
            if exe.is_file() and (exe.suffix == ".exe" if os.name == "nt" else os.access(exe, os.X_OK)):
                return str(exe)
    return shutil.which("ffmpeg")


def ready():
    try:
        device = setup.DEVICE.read_text(encoding="ascii").strip()
        if device in ("cpu", "cuda") and setup.PY.is_file() and ffmpeg() and all(
                (specialist.MODELS / f).is_file() for f in specialist.FILES):
            return device
    except (OSError, ValueError):
        pass
    return ""


def preferences():
    try:
        data = json.loads(PREFS.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


def browse():
    try:
        import tkinter
        from tkinter import filedialog
        win = tkinter.Tk()
        try:
            win.withdraw()
            win.attributes("-topmost", True)
            return filedialog.askdirectory(parent=win, title="Choose the folder with videos and scripts", mustexist=True)
        finally:
            win.destroy()
    except Exception:
        raise ValueError("The folder picker is unavailable. Paste the folder path in the box instead.") from None


def scan(folder, recheck, cancelled, progress=None):
    t.check_folder(folder)
    pairs, skipped, _, unreadable = t.scan_pairs([folder], cancelled=cancelled, progress=progress, strict_root=True)
    if not pairs:
        if unreadable:
            raise ValueError(f"No pairs found. Could not list {len(unreadable)} folder(s), including {unreadable[0]}.")
        raise ValueError("Folder accessible, but no matching pairs. Use names like scene.mp4 and scene.funscript.")
    index, seen, todo, done = t.trained_index(str(CACHE)), set(), [], 0
    for i, (v, sc) in enumerate(pairs, 1):
        if progress and (i == 1 or i % 25 == 0):
            progress(f"Checking script {i} of {len(pairs)}...")
        if cancelled():
            raise t.StopRequested()
        state, fp = t.pair_status(argparse.Namespace(cache=str(CACHE)), v, sc, index)
        if state == "bad":
            skipped.append((v, "unreadable script or fewer than four actions"))
        elif fp in seen:
            skipped.append((v, "duplicate script"))
        elif state == "done" and not recheck:
            done += 1
            seen.add(fp)
        else:
            todo.append((v, sc))
            seen.add(fp)
    skipped.extend((p, "cannot read folder") for p in unreadable)
    return todo, done, skipped


def emit(message, percent=None, state="working", video=None):
    print("\n@status " + json.dumps(dict(message=message, percent=percent, state=state, video=video)), flush=True)


class VideoProgress:
    """Report finished intervals separately from queue position and in-flight work."""
    def __init__(self, index, total, video):
        self.title = f"Video {index} of {total}   |   {Path(video).name}"
        self.recent = []
        self.fresh = self.extra = 0
        self.last_sent = -1

    def begin(self, number, total, start, end, last):
        self.done, self.total = number - 1, total
        self.at, self.end, self.last = start, end, last
        self.started = time.monotonic()
        self.verifying = False

    def verify(self):
        self.verifying = True
        self.extra += 1

    def stage(self, name):
        recent = sum(self.recent) / len(self.recent) if self.recent else None
        eta = round(recent * (self.total - self.done)) if len(self.recent) >= 3 else None
        self.last_sent = time.monotonic()
        emit(self.title, int(100 * self.done / self.total), video=dict(
            done=self.done, total=self.total, analyzed=self.fresh, extra=self.extra, at=t.fmt_time(self.at),
            last=t.fmt_time(self.last), stage=name, seconds=round(recent, 1) if recent else None,
            eta=eta, in_slice=round(self.last_sent - self.started, 1)))

    def complete(self, queried):
        self.done += 1
        self.at = self.end
        queried = queried or self.verifying
        if queried:
            self.fresh += 1
        self.recent = (self.recent + [time.monotonic() - self.started])[-20:]
        if self.done == self.total:
            self.stage("Finalizing video")
        elif not queried and time.monotonic() - self.last_sent >= .5:
            self.stage("Reading saved labels or idle intervals")


def worker(job):
    """Child process in the private environment. The key arrives via stdin only."""
    t.STOP.cancelled = Path(job["stop"]).exists
    args = argparse.Namespace(cache=str(CACHE), training=job["folder"], vlm_url=URL, urlopen=open_local,
                              model=job["model"], api_key=job["key"], timeout=300, device=job["device"],
                              window=job["window"], fast=job["fast"], no_system=job["no_system"], frames=4, width=640, recheck=job["recheck"],
                              hybrid=True, script=None, labels_csv=None, labels=None, vlm_notes=False,
                              report=job.get("report"), per_label=10, consensus=job.get("consensus", False))
    if job["action"] in ("personal","preview","stage26"):
        os.environ.update(OPENBLAS_NUM_THREADS="2", MKL_NUM_THREADS="2", OMP_NUM_THREADS="2")
        try:
            import personal
        except ImportError as exc:
            raise ValueError("Personal learning needs NumPy. Use Advanced options → Install / repair.") from exc
        def dense(video, w):
            if not getattr(args, "specialist", None):
                emit("Loading the installed classifier for local embeddings")
                t.load_specialist(args)
            times = [w["start"]+(w["end"]-w["start"])*f for f in (.125,.375,.625,.875)]
            return personal.encode(args.specialist, t.grab_many(video,times,640))
        preview = job["action"]=="preview"
        if job["action"] == "stage26" or job.get("v26"):
            import learning26
            learning26.run(t, CACHE, new_memory(), emit, dense if job.get("dense") and not preview else None,
                           args.training, job.get("taste"), job.get("mode","strict"), job.get("temp"), verify_args=args)
            return
        target = job["temp"] if preview else OUT.with_name("motion_library.personal.json")
        personal.run(t,CACHE,target,new_memory(),emit,dense if job.get("dense") and not preview else None,
                     args.training,job.get("taste"),preview)
        return
    if job["action"] == "refine":
        import refine
        def extract(video, w):
            if not getattr(args, "specialist", None):
                emit("Loading local classifier for missing frames")
                t.load_specialist(args)
            frames = t.grab_many(video, [w["start"]+(w["end"]-w["start"])*f
                                         for f in (.125, .375, .625, .875)], 640)
            if len(frames) != 4 or not all(frames):
                return None
            args.specialist.score(frames)
            return getattr(args.specialist, "descriptor", None)
        adaptive = job.get("adaptive", False)
        output = "motion_library.adaptive.json" if adaptive else "motion_library.refined.json"
        report = refine.run(t, CACHE, OUT.with_name(output), new_memory(), emit, extract,
                            job.get("taste"), adaptive=adaptive, training_dir=args.training)
        if adaptive:
            report["stamp"] = t.analysis_stamp(CACHE)
            report["queue"] = sorted(report["queue"], key=lambda r:(-r["priority"],r["rank"],r["video"]))[:12]
        t.write_json(str(CACHE / ("adaptive.json" if adaptive else "refinement.json")), report, indent=1)
        return
    if job["action"] == "benchmark":
        emit("Comparing both predictions on checked labels...")
        t.benchmark(args)
        return
    emit("Loading the frame classifier. This can take a minute...")
    t.load_specialist(args)

    def extract(video, w, i, total):
        if t.STOP.check():
            raise t.StopRequested()
        emit(f"Learning from saved labels • {i} of {total} older examples", int(100*(i-1)/total))
        s, e = w["start"], w["end"]
        frames = t.grab_many(video, [s+(e-s)*f for f in (.25, .75)], 640)
        if not all(frames):
            return None
        args.specialist.score(frames)
        return getattr(args.specialist, "descriptor", None)

    args.shortcut = job.get("shortcut", False)
    try:
        args.memory = new_memory()
        index = {}
        report = args.memory.fit(t.saved_analyses(str(CACHE)), extract,
                                 resolver=lambda data: t.resolve_media(data, args.training, index)[0])
    except sqlite3.Error:
        if job["action"] == "learn":
            raise ValueError("Unable to read visual memory. Check the cache folder and free space.") from None
        args.memory = None
        emit("Visual memory unavailable. Continuing with the regular classifier.")
    if job["action"] == "learn":
        emit(f"Learned from {report['examples']} checked examples. "
             f"{report['missing']} unavailable. Reopen Review labels to see suggestions.", 100, "done")
        return
    if job["action"] == "retry-unknown":
        args.progress = VideoProgress(1, 1, job["sid"])
        fixed, attempted = t.retry_unknowns(args, job["sid"])
        emit(f"Recovered {fixed} of {attempted} retried intervals. Reopen Review labels to see the results."
             if attempted else "No new unknowns to retry with these settings. Review the remaining intervals.",
             100, "done")
        return
    pairs = job["pairs"]
    for i, (video, script) in enumerate(pairs):
        if t.STOP.check():
            raise t.StopRequested()

        args.progress = VideoProgress(i+1, len(pairs), video)
        emit(args.progress.title + "   |   Loading script and saved work...", 0)
        if t.run_analyze(args, [args.training], pairs=[(video, script)], base=args.training) is None:
            raise t.StopRequested()


def child():
    job = json.load(sys.stdin)
    try:
        worker(job)
    except t.StopRequested:
        return
    except (Exception, SystemExit) as exc:
        emit(str(exc) if str(exc) not in ("1", "") else "Check that LM Studio is running with a vision model.", state="error")
        sys.exit(1)


def summary26(report):
    return {**report, "changes":report.get("decisions",[]), "decisions":[]}


def switch_runtime(device, execute):
    if device not in ("cuda", "cpu"):
        raise ValueError("Choose CPU or CUDA.")
    try:
        execute(setup.PY, setup.CHECK, device)
    except ValueError as exc:
        raise ValueError("Device test failed. Current device retained. CUDA needs a CUDA installation. "
                         "Use Repair only if needed. " + str(exc)[-150:]) from exc
    tmp = setup.DEVICE.with_suffix(".tmp")
    tmp.write_text(device, encoding="ascii")
    os.replace(tmp, setup.DEVICE)


class Desktop:
    def __init__(self):
        self.output = OUT
        self.refinement = None
        self.retry_video = ""
        self.background = ""
        self.revision = self.job_id = 0
        self.refreshing = False
        self.token = secrets.token_urlsafe(32)
        self.stop = HOME / ("stop-" + self.token[:12])
        self.lock = threading.RLock()
        self.busy = False
        self.phase = dict(state="idle", message="")
        self.updated = time.monotonic()
        self.closed = threading.Event()
        self.device = ready()
        self.memory = None
        self.learning_error = ""
        self.learn()
        if version := release26.active(CACHE):
            try:
                saved = json.loads((CACHE/f"personal-{version}.json").read_bytes())
                self.refinement = summary26(saved)
                self.refinement["stale"] = saved.get("stamp") != t.analysis_stamp(CACHE)
                if not saved.get("staged"):
                    self.output = OUT.with_name(f"motion_library.personal-{version}.json")
            except (OSError, ValueError, TypeError):
                self.refinement = None
        if exe := ffmpeg():
            os.environ["HANDY_FFMPEG"] = exe

    def learn(self):
        # Fit from the checked rows on disk. The launcher needs no ML dependencies.
        self.learning_error = ""
        try:
            if CACHE.is_dir():
                memory = new_memory()
                memory.fit(t.saved_analyses(str(CACHE)))
                self.memory = memory
        except (OSError, ValueError, sqlite3.Error):
            self.memory = None
            self.learning_error = "Could not read the local visual memory. Check free space and cache permissions."

    def queue_learning(self):
        # Called under lock. Collapse rapid saves and publish only a current generation.
        if self.refinement:
            self.refinement["stale"] = True
        if not self.device or not (HOME/"personal-auto").is_file():
            return
        self.revision += 1
        self.background = "Updating personal suggestions from saved checks…"
        if not self.refreshing:
            self.refreshing = True
            threading.Thread(target=self.refresh_checks, daemon=True).start()

    def refresh_checks(self):
        temp = CACHE / ("preview-"+secrets.token_hex(8)+".json")
        while True:
            with self.lock:
                rev, job_id = self.revision, self.job_id
            time.sleep(.4)
            try:
                version = release26.active(CACHE)
                job = dict(action="preview",v26=bool(version),mode="sequence" if version=="028" else "strict",folder="",model="",key="",device="cpu",window=3,
                           fast=False,no_system=False,recheck=False,stop=str(self.stop),temp=str(temp))
                env = dict(os.environ,PYTHONUTF8="1")
                env.pop("VLM_API_KEY",None)
                subprocess.run([setup.PY,"-u",Path(__file__),"--worker"], cwd=ROOT,env=env,
                               input=json.dumps(job),text=True,encoding="utf-8",
                               stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=180)
                with self.lock:
                    if rev==self.revision and job_id==self.job_id and not self.busy and not self.closed.is_set():
                        preview = json.loads(temp.read_text(encoding="utf-8"))
                        if preview["stamp"] != t.analysis_stamp(CACHE):
                            raise ValueError("Cache changed")
                        os.replace(temp,CACHE/(f"personal-review-{version}.json" if job["v26"] else "personal-review.json"))
                        self.background = "Personal suggestions updated. Reopen Review labels. Build again to update your export."
            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                with self.lock:
                    if rev==self.revision and job_id==self.job_id:
                        self.background = "Checks saved. Build the personal library again to refresh suggestions."
            finally:
                with contextlib.suppress(OSError):
                    temp.unlink()
            with self.lock:
                if rev==self.revision or self.busy or self.closed.is_set():
                    self.refreshing = False
                    return

    def allowed(self, req):
        origin = self.server.url.rstrip("/")
        return (req.headers.get("Host") == origin[7:] and req.headers.get("Origin", origin) == origin
                and req.headers.get("Sec-Fetch-Site", "none") in ("none", "same-origin")
                and (req.command != "POST" or req.headers.get_content_type() == "application/json"))

    @staticmethod
    def page():
        return Path(__file__).with_name("desktop.html").read_bytes()

    def status(self):
        with self.lock:
            return dict(**self.phase, stage_age=int(time.monotonic()-self.updated),
                        busy=self.busy, device=self.device, cache=any(CACHE.glob("*.analysis.json")),
                        refinement=self.refinement,retry_video=self.retry_video,
                        background=self.background,refreshing=self.refreshing,
                        learning=self.memory.report if self.memory else {}, learning_error=self.learning_error,
                        output=str(self.output) if self.output.is_file() else "")

    def update(self, message, percent=None, state="working", video=None):
        with self.lock:
            if state == "working" and self.stop.exists():
                return
            self.updated = time.monotonic()
            self.phase = dict(message=message, percent=percent, state=state, video=video)

    def command(self, req):
        token = req.headers.get("X-Trainer", "")
        if not secrets.compare_digest(token.encode(), self.token.encode()):
            return req.send(403, dict(error="Reopen the link printed in the trainer window."))
        try:
            length = int(req.headers.get("Content-Length", 0))
            if not 0 < length <= 65536:
                raise ValueError("Invalid request size.")
            obj = json.loads(req.rfile.read(length))
            if not isinstance(obj, dict):
                raise ValueError("Invalid request.")
            result = self.dispatch(obj)
        except (ValueError, TypeError, OSError) as exc:
            result = dict(error=str(exc))
        req.send(200, result)

    def dispatch(self, obj):
        action = obj.get("action")
        key = obj.get("key") or os.environ.get("VLM_API_KEY", "")
        if action == "init":
            return dict(**self.status(), prefs=preferences(),auto=not (HOME/"personal-off").exists())
        if action == "status":
            return self.status()
        if action == "models":
            return models(key)
        if action == "browse":
            folder = browse()
            return dict(folder=t.normalize_folder(folder) if folder else "")
        if action in ("check-folder", "review-folder"):
            folder = str(obj.get("folder", "")).strip()
            if action == "review-folder" and not folder:
                return {}
            try:
                folder = t.check_folder(t.normalize_folder(folder))
            except ValueError:
                if action == "review-folder" and getattr(self, "server", None):
                    self.server.training_dir = None
                    self.server.listing = {}
                raise
            if getattr(self, "server", None):
                self.server.training_dir = folder
                self.server.listing = {}
            return dict(folder=folder)
        with self.lock:
            if action == "stop" and self.busy and self.phase["state"] == "working":
                self.stop.touch()
                self.update("Stopping after the current operation. Keep this window open.", state="stopping")
                return {}
            if self.busy:
                raise ValueError("A job is already running.")
            if action == "quit":
                threading.Timer(.3, self.closed.set).start()
                return {}
            if action == "show":
                if os.name == "nt" and self.output.is_file():
                    subprocess.Popen(["explorer.exe", "/select,", str(self.output)])
                return dict(path=str(self.output))
            if action == "recover":
                count = t.recover_saved(str(CACHE), str(obj.get("sid", "")))
                if count and self.refinement:
                    self.refinement["stale"] = True
                self.update(f"Recovered {count} intervals as oral_unspecified from saved evidence. Reopen Review labels.",
                            100, "done")
                return {}
            if action in ("learn", "refine", "personal", "stage26", "runtime", "publish26") and not self.device:
                raise ValueError("Install the frame classifier first.")
            if action not in ("train", "benchmark", "build", "repair", "retry-unknown", "learn", "refine", "personal", "stage26", "runtime", "publish26"):
                raise ValueError("Unknown operation.")
            window = int(obj.get("window", 3))
            if window not in (3, 5, 10):
                raise ValueError("Choose a listed interval.")
            folder = str(obj.get("folder", "")).strip().strip('"')
            if action == "train" or (action in ("benchmark", "retry-unknown", "refine", "learn", "personal", "stage26", "publish26") and folder):
                folder = t.normalize_folder(folder)
            job = dict(action=action, window=window, fast=obj.get("fast") is True,
                       dense=obj.get("dense") is True, auto=obj.get("auto") is True,
                       adaptive=action=="refine" and obj.get("adaptive") is True,
                       consensus=obj.get("consensus") is True and action in ("train", "benchmark", "build"),
                       shortcut=action=="train" and obj.get("shortcut") is True,
                       recheck=bool(obj.get("recheck")), key=key, folder=folder,
                       model=str(obj.get("model", "")), device=self.device or "cpu", stop=str(self.stop))
            if action == "retry-unknown":
                job["sid"] = str(obj.get("sid", ""))
                if job["sid"] not in t.analysis_files(str(CACHE)):
                    raise ValueError("Choose a saved video first.")
            if action in ("stage26","publish26"):
                mode = obj.get("mode","strict")
                if mode not in ("strict","supported","validated","verify","sequence","sequence_verify"):
                    raise ValueError("Choose a recovery mode.")
                job.update(mode=mode, digest=obj.get("digest"),
                           key=key if mode in ("verify","sequence_verify") and action=="stage26" else "")
                if action == "publish26" and (not self.refinement or self.refinement.get("stale")
                        or mode != self.refinement.get("mode") or not self.refinement.get("staged") or job["digest"] != self.refinement.get("digest")):
                    raise ValueError("Run Preview changes again first.")
            if action in ("repair","runtime") or not self.device:
                job["device"] = "cuda" if obj.get("device") == "cuda" else "cpu"
            if action != "build" and (not self.device or action == "repair") and obj.get("install") is not True:
                raise ValueError("Confirm the local installation first.")
            self.stop.unlink(missing_ok=True)
            self.busy = True
            self.job_id += 1
            if self.refinement and action in ("train","retry-unknown"):
                self.refinement["stale"] = True
            self.retry_video = ""
            self.background = ""
            self.update("Checking your setup...")
            threading.Thread(target=self.task, args=(job,), daemon=True).start()
            return {}

    def execute(self, *cmd):
        """Run a setup step and show its latest progress without saving a log."""
        step = self.phase["message"]
        env = dict(os.environ, PYTHONUTF8="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
        env.pop("VLM_API_KEY", None)
        with subprocess.Popen(list(map(str, cmd)), cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                              errors="replace") as proc:
            last = ""
            for line in proc.stdout:
                if line.strip():
                    last = line.strip()
                    self.update(step + "   |   " + last[:145], state="install")
            if proc.wait():
                raise ValueError("Setup stopped. Check internet access and free space, then try again. "
                                 "For CUDA problems, choose CPU in Advanced and click Repair. " + last[:240])

    def launch(self, job):
        env = dict(os.environ, PYTHONUTF8="1")
        env.pop("VLM_API_KEY", None)
        with subprocess.Popen([setup.PY, "-u", Path(__file__), "--worker"], cwd=ROOT, env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace") as proc:
            proc.stdin.write(json.dumps(job))
            proc.stdin.close()
            last = ""
            for line in proc.stdout:
                if line.startswith("@status ") and not self.stop.exists():
                    self.update(**json.loads(line[8:]))
                elif line.strip():
                    last = line.strip()
            if proc.wait() and not self.stop.exists():
                if self.phase["state"] == "error":
                    raise ValueError(self.phase["message"])
                raise ValueError("The trainer stopped. Try Advanced > Repair, then retry. " + last[:220])

    def task(self, job):
        try:
            self.perform(job)
        except t.StopRequested:
            self.update("Stopped. Click Fill missing examples to resume." if job["action"] == "learn"
                        else "Stopped. Choose the same settings and start again to resume.", state="paused")
        except (Exception, SystemExit) as exc:
            self.update(str(exc), state="error")
        finally:
            with self.lock:
                self.device = ready()
                if job["action"] in ("learn", "train", "retry-unknown", "refine"):
                    self.learn()
                if (job["action"]=="retry-unknown" and self.phase["state"]=="done"
                        and self.phase["message"].startswith("Recovered ")):
                    self.retry_video = job["sid"]
                self.busy = False
                self.stop.unlink(missing_ok=True)

    def check_vision(self, job):
        self.update("Checking LM Studio with a test image before using your videos...")
        found = models(job["key"])
        if job["model"] not in found.get("models", []):
            raise ValueError(found.get("error", "Choose a listed vision model. Click Retry to refresh the list."))
        probe = argparse.Namespace(vlm_url=URL, model=job["model"], api_key=job["key"],
                                   urlopen=open_local, timeout=120)
        err = t.self_test(probe)
        job["no_system"] = getattr(probe, "no_system", False)
        if err:
            raise ValueError(t.explain(err))

    def perform(self, job):
        action, folder = job["action"], job["folder"]
        if folder and getattr(self, "server", None):
            self.server.training_dir = folder
            self.server.listing = {}
        if action == "runtime":
            self.update("Testing the selected classifier without reinstalling…",state="install")
            switch_runtime(job["device"], self.execute)
            return self.update("Classifier ready on "+job["device"].upper()+". No packages changed.",100,"ready")
        if action in ("build", "refine", "personal", "stage26", "publish26"):
            self.update("Building the library from saved training...", state="building")
            taste = t.find_taste(argparse.Namespace(taste=None, cache=str(CACHE)))
            if not taste and folder and (Path(folder) / "handy-profile.json").is_file():
                taste = str(Path(folder) / "handy-profile.json")
            version = release26.suffix(job.get("mode"))
            if action == "publish26":
                dest = OUT.with_name(f"motion_library.personal-{version}.json")
                self.refinement = summary26(release26.publish(t, CACHE, dest, taste, job["digest"], version))
                self.output = dest
                return self.update("Saved "+dest.name+". Earlier libraries are unchanged.",100,"built")
            if action in ("personal", "stage26"):
                job.update(no_system=False,fast=False,taste=taste)
                if action == "stage26" and job["mode"] in ("verify","sequence_verify"):
                    self.check_vision(job)
                else:
                    job["key"] = ""
                self.update("Fitting personal classifier from your checked labels…")
                self.launch(job)
                if self.stop.exists():
                    raise t.StopRequested()
                modern = action == "stage26"
                report = json.loads((CACHE/(f"personal-{version}.json" if modern else "personal.json")).read_bytes())
                if modern:
                    (CACHE/f"active-{version}").touch()
                if not modern or version != "028":
                    (CACHE/"active-028").unlink(missing_ok=True)
                if not modern or version == "026":
                    (CACHE/"active-027").unlink(missing_ok=True)
                if not modern:
                    (CACHE/"active-026").unlink(missing_ok=True)
                self.refinement = summary26(report) if modern else {k:v for k,v in report.items() if k not in ("decisions","blocked")}
                if not modern:
                    self.output = OUT.with_name("motion_library.personal.json")
                marker = HOME/"personal-auto"
                if job.get("auto"):
                    marker.touch()
                    (HOME/"personal-off").unlink(missing_ok=True)
                else:
                    marker.unlink(missing_ok=True)
                    (HOME/"personal-off").touch()
                c = report["counts"]
                if modern:
                    return self.update(f"Preview ready. {c.get('filled',0)} unknowns filled. Review changes in step 4, then save your 0.{version[1:]} library.",100,"built")
                return self.update(f"Personal library ready. {c.get('filled',0)} unknowns filled, "
                                   f"{c.get('replaced',0)} predictions revised, {c.get('suggestions',0)} suggestions for review. "
                                   f"Import {self.output.name}.",100,"built")
            if action == "refine":
                job.update(no_system=False, key="", fast=False, taste=taste)
                self.update("Learning from your saved checks…")
                self.launch(job)
                if self.stop.exists():
                    raise t.StopRequested()
                adaptive = job.get("adaptive", False)
                log = CACHE / ("adaptive.json" if adaptive else "refinement.json")
                report = json.loads(log.read_text(encoding="utf-8"))
                report.pop("decisions", None)
                report.pop("blocked", None)
                self.refinement = report
                self.output = OUT.with_name("motion_library.adaptive.json" if adaptive else "motion_library.refined.json")
                counts = report["counts"]
                mode = "Adaptive" if adaptive else "Refined"
                return self.update(f"{mode} library ready. Personal matches filled {counts.get('filled', 0)} unknowns "
                                   f"and revised {counts.get('replaced', 0)} predictions. Import {self.output.name}.",
                                   100, "built")
            consensus = job.get("consensus", False)
            dest = OUT.with_name("motion_library.consensus.json") if consensus else OUT
            summary = t.build(argparse.Namespace(analyses=[str(CACHE)], out=str(dest), consensus=consensus,
                                       min_confidence=.5, max_motifs=60,
                                       ignore=None, taste=taste, summary_url="", summary_model="", model="", api_key=""))
            self.output = dest
            if summary:
                return self.update(f"Consensus library ready. Added {summary['included_seconds']:.1f} s from saved evidence. "
                                   f"Import {dest.name}. Original library unchanged.", 100, "built")
            return self.update("Library ready. In Marinara, open Handy Adaptive settings and choose Import motion_library.json.",
                               100, "built")
        if action == "train":
            self.update("Matching videos and scripts in this folder and its subfolders...")
            todo, done, skipped = scan(folder, job["recheck"], self.stop.exists, self.update)
            if not todo and done:
                return self.update(f"All {done} usable pairs are already trained. Review labels, build, or select Recheck.", 100, "done")
            if not todo:
                raise ValueError("No usable scripts. Check that each file contains at least four actions.")
        if action == "learn":
            job.update(no_system=False, key="")
            self.update("Loading the classifier to learn from saved labels...")
            self.launch(job)
            if self.stop.exists():
                raise t.StopRequested()
            return
        if action != "repair":
            self.check_vision(job)
        if self.stop.exists():
            raise t.StopRequested()
        if not self.device or action == "repair":
            setup.install(job["device"], self.execute, lambda msg: self.update(msg, state="install"))
            if not ffmpeg():
                raise ValueError("Video tools are missing. Choose Advanced > Repair.")
            os.environ["HANDY_FFMPEG"] = ffmpeg()
            if action == "repair":
                return self.update("Setup complete. You can start training.", state="ready")
        if self.stop.exists():
            raise t.StopRequested()
        if action == "benchmark":
            job["report"] = str(HOME / time.strftime("comparison-%Y%m%d-%H%M%S.json"))
        elif action != "retry-unknown":
            self.update(f"Checking video lengths for {len(todo)} pairs...")
            job["pairs"] = []
            for i, (video, script) in enumerate(todo, 1):
                self.update(f"Checking video length {i} of {len(todo)}...")
                if self.stop.exists():
                    raise t.StopRequested()
                if t.script_overrun(video, script):
                    skipped.append((video, "script extends past the video"))
                else:
                    job["pairs"].append((video, script))
            if skipped:
                CACHE.mkdir(exist_ok=True)
                (CACHE / "unpaired.txt").write_text("".join(f"{v}   {why}\n" for v, why in skipped), encoding="utf-8")
            if not job["pairs"]:
                raise ValueError("No usable pairs. See handy_cache/unpaired.txt for details.")
            self.server.training_dir = folder
            t.write_json(str(PREFS), {k: job[k] for k in ("folder", "window", "model", "fast", "shortcut", "consensus")})
        if self.stop.exists():
            raise t.StopRequested()
        self.update("Starting the local classifier...")
        self.launch(job)
        if self.stop.exists():
            raise t.StopRequested()
        if action == "retry-unknown":
            return
        if action == "benchmark":
            results = json.loads(Path(job["report"]).read_text(encoding="utf-8"))
            if "consensus" in results:
                c = results["consensus"]
                return self.update(f"Checked {results['windows']} samples across {len(results['by_source'])} source(s). "
                                   f"Exact accuracy: hybrid {results['accuracy']:.1%}, consensus {c['accuracy']:.1%}. "
                                   f"Coverage {results['coverage']:.1%} → {c['coverage']:.1%}. Details in {job['report']}",
                                   100, "compared")
            return self.update(f"Checked {results['windows']} samples. Accuracy changed from "
                               f"{results['first_pass']['accuracy']:.0%} to {results['accuracy']:.0%}. "
                               f"Hybrid coverage {results['coverage']:.0%}. Details in {job['report']}", 100, "compared")
        note = f" {len(skipped)} skipped. See handy_cache/unpaired.txt." if skipped else ""
        next_step = "Build the consensus library or refine using your saved checks." if job.get("consensus") else "Review and save your corrections next."
        self.update(f"Finished {len(job['pairs'])} pair(s). {done} already trained.{note} {next_step}",
                    100, "done")


def acquire(handle):
    """One control page per installation. The OS releases the lock after a crash."""
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def main():
    HOME.mkdir(exist_ok=True)
    link = HOME / "session"
    with (HOME / "launcher.lock").open("a+b") as handle:
        if not acquire(handle):
            url = link.read_text(encoding="ascii") if link.exists() else ""
            if re.fullmatch(r"http://127[.]0[.]0[.]1:[0-9]+/trainer#[a-zA-Z0-9_-]{43}", url):
                print("Reopening the existing trainer.")
                if webbrowser.open(url):
                    return
            sys.exit("The trainer is already running. Use the address in the first launcher window.")
        try:
            serve(link)
        finally:
            link.unlink(missing_ok=True)


def serve(link):
    t.adopt_old_cache()
    app = Desktop()
    folder = preferences().get("folder") or str(ROOT / "training")
    with t.ReviewServer(str(CACHE), folder, desktop=app) as server:
        app.server = server
        url = server.url + "trainer#" + app.token
        print("Keep this window open until you choose Exit in the trainer.")
        print("If the page does not open, paste this private address into your browser:\n" + url, flush=True)
        if sys.argv[1:] == ["--check"]:
            with open_local(server.url + "trainer", timeout=5) as response:
                assert b"Handy Adaptive" in response.read()
            print("Trainer startup check passed.")
            return
        link.write_text(url, encoding="ascii")
        with contextlib.suppress(Exception):
            webbrowser.open(url)
        app.closed.wait()


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        child()
    else:
        try:
            main()
        except KeyboardInterrupt:
            pass
        except OSError as exc:
            sys.exit(f"Could not open the trainer. Extract the ZIP to a short, writable folder and try again.\n{exc}")
