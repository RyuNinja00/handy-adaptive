# Handy Adaptive: hand-off

State at 13 Dec 2026: **v0.17.4**, `main` at 819a3e5, CI green, nothing open. Background in `CONTEXT.md`, reasons in
`DECISIONS.md`. A copy of these three files is also kept in the Claude Project "Handy-Adaptive" (`claude/…`); if they
differ, the repo is the source of truth.

## Where the user is right now
They are running the trainer on their Windows PC over `\\KIARASDEN\Private` with LM Studio (Qwen3 VL 8B Instruct
Abliterated). The session ended at the model step:
- Their LM Studio API server was **stopped** (log said "Server stopped") and they had copied the address of LM Studio's
  *internal* llama.cpp server (a random port, which answers 401). Told them: set Developer > Status to Running, use the
  "Reachable at" address (port 1234 by default), check `/v1/models` in a browser, then re-run `Train.bat`.
- **Unknown:** whether that worked, whether training finished, how good the labels are. Their next message will tell you.
  Ask them to paste the console output if something stopped.
- They asked whether scrolled-off console text means lost training. It does not (progress is in `handy_cache/`, saved after
  every slice). They noticed there is no text log.

## What shipped (all merged to main, newest last)
| PR | What |
|---|---|
| #23 | Trainer in Docker for Unraid: searches every folder, skips trained pairs, quiet summary. |
| #24 | Pause/Resume on the control page; finished-only export; survives restarts. |
| #25 | Double-check fixes found by review. |
| #26 | CI fix: stale release zip had been failing "Verify extension and release packages" (failure emails). |
| #27 | Refusing-model safeguard in the trainer (0.17.0). |
| #28 | 0.17.1: replies cut by a dropped connection are still read (`catchUp`); one picture per reply next to Likeness (`handyPicture` handshake); partial `extra` patches. Likeness PR #33 (4.4.3) is the other half. |
| #29 | `docker/install-unraid.sh` one-command install/update + `tests/unraid_install.sh` (no version bump: not zipped). |
| #30 | 0.17.2: guided mode searches every sub-folder of one folder (shared `scan_pairs`), summary, `unpaired.txt`, skips trained. |
| #31 | 0.17.3: Windows crash (cp1252 decoding of ffmpeg output) fixed; length check only for pairs still to train. |
| #32 | 0.17.4: guided mode asks for the model server's API key on 401/403; bad address asks again. |

## Verified and not verified
- **Verified here (mocks):** the whole `npm test` chain (device simulation, trainer tests with a mock vision model, Unraid
  installer with stand-in docker/curl, Marinara build in a browser with 37 checks), Likeness 4.4.4 together with Handy 0.17.1.
- **Never run for real:** the Handy hardware with 0.17.x; Marinara on the real server with a phone that sleeps; the Unraid
  installer and container (`docker build`, container start, WebUI link, token download); guided mode with real videos and a
  real vision model beyond the user's first attempt; LM Studio's API-key flow.
- **Found by real use (mocks missed these):** the cp1252 crash (0.17.3); no API-key question and a quit-on-first-error
  address prompt (0.17.4); port confusion with LM Studio's internal server (documented, no code change).
- One unexplained e2e flake once: `marinara_e2e.mjs` timed out at the "explained" picture-settings step; it passed every
  later run and 4/4 on a clean main. Look at it first if CI ever fails there.

## Open items and candidates (nothing here is promised; ask before building)
1. **Training log file.** The console scrolls and the trainer keeps no text log. Write `handy_cache/training.log` (the same
   progress lines, appended) and say where it is in the summary. Likely next request.
2. **First real training run:** wait for the user's report. If labels look wrong, the review page (`review.html`) and the
   detail level are the first tools; Qwen3-VL's own warning about needing 1024 image tokens may matter for accuracy
   (`--image-min-tokens 1024` is an LM Studio/llama.cpp setting, not ours).
3. **Unraid installer first run:** ask the user to try it and paste any error. If the Docker tab shows no WebUI link, try
   adding `net.unraid.docker.managed=dockerman`.
4. **Funscripts with a UTF-8 byte-order mark** are counted as "unusable script": `load_funscript` opens with
   `encoding="utf-8"`; `utf-8-sig` would accept them. Small, not done, add a test if you do.
5. **Control page extras:** per-slice progress, an optional password, GHCR image publishing (would remove the token step).
6. **CLI `analyze`** is still one folder at a time (deliberate; see DECISIONS.md).
7. **Likeness side:** the throwaway combined test `/tmp/test_handy_together.py` (Handy-style replies through Likeness) was
   offered as a committed Likeness test and never answered. The sandbox copy is gone; rewrite it from DECISIONS.md if wanted.
8. The user's Application ID must stay out of every file.

## How to resume
```
git clone https://github.com/RyuNinja00/handy-adaptive   # or use the attached session's /home/claude/handy-adaptive
git switch -c fix/<topic>
npm test                                                 # ~4 min; use a long timeout
python3 scripts/package-release.py --check && node --check image-bridge/server.mjs
git diff --exit-code -- dist/marinara
```
Change anything the user downloads → bump the version in `manifest.json`, `package.json`, `README.md`, `docs/USER_GUIDE.md`,
run `node scripts/build-marinara.mjs && python3 scripts/package-release.py`, delete the old `dist/handy-adaptive-v*.zip`.
Open the PR with `gh api repos/RyuNinja00/handy-adaptive/pulls -f … -F body=@file`, wait for both CI jobs green
(`gh api repos/…/commits/<sha>/check-runs`), then ask "Merge to main now / Leave the PR open".

## What to tell the user after merging (their steps)
- Trainer fix: download `dist/handy-adaptive-v<new>.zip` from GitHub while signed in, unzip over the trainer folder, keep
  `handy_cache`, run `Train.bat` again with the same folder.
- Extension fix: import the zip, re-approve the extension, reload the tab. Activity logs: Handy's panel; for Likeness the
  **Activity log** with "Copy log".
- Unraid container: `sh /mnt/user/appdata/handy-trainer/install.sh` (updates and rebuilds; training untouched).
