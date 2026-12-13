# Handy Adaptive: context for a new session

Read this first, then `HANDOFF.md` (where things stand) and `DECISIONS.md` (why things are the way they are).
Last updated 13 Dec 2026 at v0.17.4 (main 819a3e5).

## What this is
Handy Adaptive (github.com/RyuNinja00/handy-adaptive, **private repo**) is an AI-driven, learning motion controller for
The Handy (a stroker device). It has three parts that ship from one repo:

1. **The extension** (`index.js`, `synth.js`, `charstyle.js`, `style.css`, `manifest.json`): a SillyTavern extension. The
   same unmodified code also runs in **Marinara Engine** through `marinara/st-compat.js`, which stands in for the slice of
   SillyTavern the extension uses. It turns `<handy …/>` tags in a character's replies into device motion, learns from the
   user's feedback, and runs games and picture requests.
2. **The trainer** (`trainer/trainer.py`, `Train.bat`, `train.command`): turns the user's videos plus their `.funscript`
   files into `motion_library.json` using a local vision model. The user imports that file into the extension.
3. **The Unraid container** (`docker/`): the trainer in Docker, for a big library on the user's server.

## The user and their setup (what a fix has to work in)
- Adult, uncensored use; invented adult characters only. Chats on **Marinara Engine** (mostly from an Android phone over
  Tailscale). Marinara runs on their home **Unraid server** (hostname KiarasDen, no GPU, private).
- Videos and scripts live on an SMB share named **Private** on that server (`\\KIARASDEN\Private`, `/mnt/user/Private`),
  spread over many sub-folders; a script is often in a different folder from its video. There are a lot of them.
- Their **Windows PC** (RTX 4070 Ti 12 GB, 32 GB RAM, Python via miniconda) runs the local models. Vision model:
  **LM Studio** with *Qwen3 VL 8B Instruct Abliterated* (an unfiltered vision model). Ollama also works.
- The Handy is on firmware 4 (API v3). They have an Application ID (do not write it in any file).
- They also use **Chroma Likeness** (github.com/RyuNinja00/chroma-likeness), their own Marinara extension that draws pictures.
  The two coexist (see DECISIONS.md, "Handy and Likeness").
- They test live and report briefly (for example "it just stopped", or paste a traceback). Diagnose from the code, say what
  was wrong in plain words, and say what you could not test.
- Standing preference: at the end of a build, **ask whether to push to main** (AskUserQuestion: "Merge to main now" /
  "Leave the PR open"). Never merge or push to main without a yes in the current conversation. Wait for green CI on the
  PR first.

## How the pieces work (short)
- **Motion transports:** Streaming (HDSP, pump every 20 ms), Script sync (HSSP), Buffered streaming (HSP, API v3, ticks
  every 250 ms, about 5 s buffered; falls back to HDSP if v3 isn't available). Calibration, Flip and the 0 to 1 scale sit in
  front of all three. The movement code was reviewed in 0.17.1 and no defect was found; `tests/device.sim.mjs` runs it
  against a simulated device.
- **Marinara bridge:** `marinara/st-compat.js` wraps `window.fetch` and watches Marinara's own `POST /api/generate`. It reads
  the reply from the chat after the stream ends (and catches up if the stream was cut, see DECISIONS.md). Tags are hidden
  by a display regex. The prompt is injected through a managed global lorebook entry.
- **Trainer:** slices each video into windows (10 s at Normal detail), asks the vision model what act is happening, joins that
  to measured script statistics (rate, depth, pauses), and keeps one `*.analysis.json` per video in `handy_cache/`
  (saved after every slice, atomically). `build` merges them into `motion_library.json`.
  - Guided mode (no options; `Train.bat`): 5 steps (folder, vision model, acts and detail, review page, build). It searches
    every sub-folder with the same `scan_pairs` the container uses.
  - `trainer.py auto <folder>`: unattended, skips already-trained pairs, writes a quiet summary, has a Pause/Resume control
    page on port 8765, and survives restarts.
  - `trainer.py analyze` is still one folder at a time.
- **Pairing rules (`scan_pairs`):** a video's script has the same name (capitals and `name.mp4.funscript` ignored) in the same
  folder, or a parallel folder with the same name, or is the only script with that name anywhere. Unclear means left out and
  listed in `handy_cache/unpaired.txt`. Hidden folders, `#recycle` and `._` files are ignored. A script far longer than its
  video is left out. Already-trained pairs are recognised by what the script does, so renamed copies are not retrained.
- **Docker:** `docker/Dockerfile` (python:3.12-slim, ffmpeg, tini). `docker/install-unraid.sh` is the one-command
  install/update (private repo, so it needs a read-only fine-grained GitHub token). Container runs as 99:100, the share is
  mounted read-only at `/data`, results at `/config` (`/mnt/user/appdata/handy-trainer`).

## Working in the repo
- Branch (`fix/…` or `feat/…`), never commit to main directly. Open PRs with `gh api repos/RyuNinja00/handy-adaptive/pulls`
  and a body file (`gh pr create` once printed no link; the REST call works).
- **Version bump for anything the user downloads** (extension files, trainer, README, TRAINING, USER_GUIDE, MARINARA):
  `manifest.json` and `package.json` version, `v0.x.y` in README and USER_GUIDE, then
  `node scripts/build-marinara.mjs && python3 scripts/package-release.py` and delete the previous
  `dist/handy-adaptive-v*.zip` (the check fails on a stale zip or stale `dist/marinara`). Docs under `docs/` that are not
  zipped (DOCKER.md, this file) and `docker/` need no bump.
- CI ("Verify extension and release packages", on push and pull request) runs `npm test`, `python3 scripts/package-release.py
  --check`, `node --check image-bridge/server.mjs` and `git diff --exit-code -- dist/marinara`. Run all of these locally
  before pushing. `npm test` takes about 4 minutes; run it with a long timeout. The chain includes the device simulation,
  the trainer tests (end to end, incremental, auto, auto edge cases, refusal, pause, acts, guided folders, API key), the
  Unraid installer test, the review page test, the Marinara build and the Marinara browser test (37 checks).
- Tests print `ok`/`FAIL` lines and end with `ALL OK` (Python) or a pass count.
- Commit messages and PR bodies end with the attribution lines the session gives.

## What the build sandbox cannot do
No Docker daemon (so the installer is tested with stand-in `docker` and `curl`), no real Handy, no real Marinara, no real
phone, no Windows, no real LM Studio or Ollama. Package installs are off. Everything about those has only been tested with
mocks: say so in every report. The user's own runs are the real test, and they have found real bugs that mocks missed
(see HANDOFF.md, "Found by real use").

## Things that look like bugs but aren't
- LM Studio's log shows `listening on http://127.0.0.1:<random port>`: that is its internal llama.cpp server for the loaded
  model, not the API. It answers 401. The API address is on LM Studio's Developer tab ("Reachable at", port 1234 by default)
  and its Status must be Running. The trainer checks port 1234 by itself.
- The Windows console drops old lines after a while. Training is not lost: progress is in `handy_cache/` after every slice.
  The trainer keeps no text log (a candidate improvement).
- The Unraid control page has no password. It is meant for the home network or Tailscale only.
