"""Handy Adaptive development toolkit. Run with python -I -B research/lab.py --help."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit import BASE, ROOT, inspect_training_cache, markdown, preservation
from connector import serve
from vision import compare_vision_models, trial

QUESTION = """Use read_file to read Inbox/{name} completely. Work offline with this report only.
Tell me what I can improve without more labeling. Separate measured results from hypotheses.
Give three prioritized experiments, their baseline, risks, stopping criteria and rollback.
Distinguish coverage, scripted motion span and real label accuracy. If no comparable checks
exist, say so. Do not edit files or settings, access the network or run device commands."""


def folder(cache=None):
    base = (Path.home() / "HandyResearchRuns").resolve()
    if cache is not None and base.is_relative_to(cache.resolve()):
        raise ValueError("Keep handy_cache separate from the research results folder.")
    base.mkdir(exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-"), dir=base))


def save(path, data):
    with path.open("x", encoding="utf-8") as f:
        f.write(data if isinstance(data, str) else json.dumps(data, indent=2, allow_nan=False))


def audit(cache):
    print("Reading saved checks and simulating four-frame schedules...", flush=True)
    report, queue = inspect_training_cache(cache)
    report["verification"] = preservation()
    out = folder(cache)
    name = "Handy-Research-" + out.name + ".md"
    save(out/name, markdown(report))
    save(out/"First-question.txt", QUESTION.format(name=name))
    save(out/"audit.json", report)
    save(out/"Private-review.json", [dict(analysis=file, seconds=s) for _,_,_,s,file in queue])
    print(f"Results in {out}\nWorkshop > Add files > select only {name}.")
    print("Use First-question.txt in a new Glimmer Workshop chat. Keep Private-review.json private.")
    print("Verification:", report["verification"])
    return out, report


def compare(paths):
    left, right = (json.loads(p.read_text(encoding="utf-8")) for p in paths)
    return compare_vision_models(left, right)


def create_experimental_branch(slug):
    """Create a local ref only. Never run from MCP or accept Git options."""
    if not re.fullmatch("[a-z0-9][a-z0-9-]{0,39}", slug):
        raise ValueError("Use a short lowercase experiment name with digits or dashes.")
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True, stderr=subprocess.PIPE).strip()
    if (not (ROOT/".git").exists() or git("branch","--show-current") != "dev/glimmer-research"
            or git("status","--porcelain")):
        raise ValueError("Start in a clean dev/glimmer-research Git checkout. Downloaded ZIPs have no Git history.")
    git("merge-base", "--is-ancestor", BASE, "HEAD")
    ref = "dev/experiment-" + slug
    git("branch", "--no-track", ref, "HEAD")
    print("Created local", ref, "at", git("rev-parse", ref), "without switching branches or pushing.")


def pick():
    from tkinter import Tk, filedialog
    window = Tk()
    window.withdraw()
    try:
        choice = filedialog.askdirectory(title="Select your existing handy_cache folder", mustexist=True)
    finally:
        window.destroy()
    if not choice:
        raise SystemExit("Cancelled. No files changed.")
    return Path(choice)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for key in ("audit","serve","vision"):
        action = sub.add_parser(key)
        action.add_argument("cache", type=Path, nargs=None if key=="vision" else "?")
        if key == "serve":
            action.add_argument("--port", type=int, default=18872)
            action.add_argument("--compare", nargs=2, type=Path, metavar=("FIRST","SECOND"))
        if key == "vision":
            action.add_argument("--media-root", type=Path, required=True)
            action.add_argument("--port", type=int, required=True)
            action.add_argument("--model", required=True)
            action.add_argument("--mode", choices=["fixed","guided"], default="fixed")
            action.add_argument("--per-label", type=int, default=3)
            action.add_argument("--send-local-frames", action="store_true", required=True)
    sub.add_parser("compare").add_argument("paths", nargs=2, type=Path)
    sub.add_parser("branch").add_argument("slug")
    sub.add_parser("verify")
    args = parser.parse_args()
    if args.command=="branch":
        return create_experimental_branch(args.slug)
    if args.command=="verify":
        checks = preservation()
        print(checks)
        return int("failed" in checks.values())
    if args.command=="compare":
        result = compare(args.paths)
        text = "# Paired first-pass results\n\nFirst and second follow argument order. " \
               "These are selected checked intervals, not an independent population test.\n\n" \
               + json.dumps(result, indent=2)
        dest = folder()/"Handy-Comparison.md"
        save(dest, text)
        print(text, "\n", dest)
        return
    if args.command=="vision":
        result = trial(args.cache, args.media_root, args.port, args.model, args.per_label, args.mode)
        dest = folder(args.cache)/"Private-trial.json"
        save(dest, result)
        print("Trial complete.", len(result["rows"]), "windows. Exclusions:",result["skipped"],"\n",dest)
        return
    cache = args.cache or pick()
    out, report = audit(cache)
    if args.cache is None and sys.platform=="win32":
        os.startfile(str(out))
    if "failed" in report["verification"].values():
        raise SystemExit("Baseline checks failed. Inspect the checkout before trying experiments.")
    if args.command=="serve":
        serve(report, compare(args.compare) if args.compare else None, args.port)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("Stopped.")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as error:
        if type(error) is ValueError:
            sys.exit(str(error))
        sys.exit(f"Research stopped ({type(error).__name__}). Check inputs, dependencies, output permissions and port.")

