# Handy Adaptive: decisions and the reasoning behind them

So a later session does not redo, or undo, work that was settled on purpose. Newest areas first inside each section.
Read `CONTEXT.md` for the background. Last updated 13 Dec 2026 at v0.17.4.

## Trainer: guided mode (0.17.2 to 0.17.4)
| Decision | Why |
|---|---|
| Guided mode asks for **one top folder** and uses the container's `scan_pairs` (every sub-folder). | The user's library is spread over many folders with scripts in different folders from their videos. One pairing routine in both modes means one set of rules to test and explain. |
| A video with no clear script (none, or two equally near) is **left out and listed** in `handy_cache/unpaired.txt`, never guessed. | A wrong pairing teaches the model the wrong motion and the user cannot see it. A listed leftover costs one rename. |
| One summary line instead of a list when there are more than 12 pairs. | A large library produced a wall of text; the user asked for quiet output. Small libraries are still listed so a first test can be checked by eye. |
| Length check (script vs video length) runs **only for pairs still to train**, with a visible "Checking N script(s)…" line. | It opens every video. Over `\\KIARASDEN\Private` that is slow and was silent. Trained pairs were already checked once. |
| `video_seconds` decodes ffprobe/ffmpeg output as UTF-8 with replacement, falls back to ffmpeg's `Duration:` line, and never raises. | Windows decoded the output as cp1252; a byte in a file name or tag made the read fail and the check crashed with a `TypeError` (found by the user's first real run). Output text is never worth crashing over. |
| Guided mode asks for the model server's **API key** on 401/403 (hidden, 3 tries, Enter skips the vision model); `VLM_API_KEY` skips the question. The key is not printed or saved. | The wizard ignored keys entirely. Not saving it keeps a secret out of `handy_cache`; the env var covers repeat use. |
| A bad server address **asks again** instead of ending the program; `http://` and `/v1` are added when left off. | The old code printed one error and quit, which made one typo cost a whole restart. |
| CLI `analyze` stays one folder at a time. | Changing it would change scripted use; guided mode and `auto` cover the library case. |
| Pressing S saves progress and exits; it does **not** build the library. | Building from partial data is a separate, deliberate choice (answer y at the end). Slices are saved atomically after each one, so even closing the window loses at most the current slice. |
| The refusing-model safeguard warns, and stops after 3 bad videos in a row (0.17.0, PR #27). | An abliterated or filtered model that refuses returns junk labels for every slice; stopping early saves hours and the user's model choice is theirs. |

## Trainer in Docker / Unraid (PR #23, #24, #29)
| Decision | Why |
|---|---|
| Recursive pair search, skip already-trained, quiet summary. | The share holds a lot of pairs in many folders; the user asked for no per-pair list. |
| Pause/Resume on a control page (port 8765); **finished-only** export; state survives restarts and shutdowns. | The user asked for a pause that writes only completed training, exports the up-to-date file and resumes where it left off, even after the server restarts. Half-finished videos are never exported. |
| Run as `99:100`, share mounted **read-only** at `/data`, results in `/config`. | Unraid's default user/group; the trainer never needs to write to the user's videos. |
| The control page has **no password**. | Home network and Tailscale only. Adding one is an open candidate (HANDOFF.md). |
| `docker/install-unraid.sh`: one command, idempotent; downloads the repo tarball (no git needed), builds, replaces the container, saves its answers and a copy of itself in `/mnt/user/appdata/handy-trainer/` so an update is one short command. | "Make the docker install an easy automatic Unraid command line thing." Unraid has curl and tar but should not need git. |
| The repo is private, so the installer needs a **read-only fine-grained GitHub token** (Contents: read). It is kept in `install.env` with mode 600 and is never printed. | The alternative (publishing an image or making the repo public) was not asked for. GHCR publishing remains an option. |
| Restart policy: `no` for train-once, `unless-stopped` when `WATCH_HOURS` > 0. | With `unless-stopped` a finished train-once container would be restarted forever. After a reboot the user re-runs the update command. |
| Only the `net.unraid.docker.webui` label, not `net.unraid.docker.managed=dockerman`. | Gives the WebUI link on the Docker tab without making Unraid believe a template manages it. Not verified on a real Unraid. |
| An unreachable vision model is a **warning**, not a stop. | The PC may simply be off when the server is set up; the container reports the same problem itself. |
| The installer is tested with stand-in `docker`/`curl` under `sh` and `bash --posix`. | There is no Docker daemon in the build sandbox; Unraid's `sh` is bash. |

## Handy and Marinara (0.8.0 to 0.17.1; PR #28)
| Decision | Why |
|---|---|
| Run the **unmodified** extension in Marinara through `marinara/st-compat.js` (a single source of truth). | A v0.3.3-based refactor was dropped when v0.7.x landed; two code paths would drift. |
| Prompt injection through a managed global **lorebook entry** (constant, depth 1, system), not Marinara's `generationGuide`. | `generationGuide` makes Marinara treat the turn as "guided" (changes group responder selection and replay records). The lorebook entry has no side effects. |
| A closed generate stream is **not a Stop**: `afterReply()` falls back to `catchUp()` (polls the chat up to 10 min, needs the same new content on two polls, then hands over). A deliberate stop (SSE `error` event) or user abort (`AbortError`) is not followed. | Read from Marinara's source: after the client disconnects the server keeps generating and saves the reply "for the client to recover". Phones sleep and drop connections, so before 0.17.1 those replies never moved the Handy. |
| `PATCH …/messages/:id/extra` sends only the keys changed; the shared `attachments` array is read, appended and written back whole, then **re-checked 5 s later**. | The endpoint is a partial merge of top-level keys. Writing a whole old copy can wipe another extension's keys (Likeness uses the same field). |
| Each extension works **alone**; they coordinate through `extra.handyPicture = {state: drawing|done|failed, at}`. Likeness leaves `done` or fresh `drawing` replies alone, waits up to 25 s for a reply whose tag asks for a picture, and strips `<handy …/>` tags before its writer reads a turn. | Without it both drew a picture for the same reply. Neither may depend on the other being installed. |
| Handy's and Likeness's ComfyUI graph, speed rules, anatomy line and address are kept **identical by hand**. | Same ComfyUI on the user's PC. Compared at Likeness 4.4.2 and identical; recheck when either changes the graph. |
| Hearts stay separate: Handy's are per game cast member, Likeness's are on Marinara character cards. | Different stores and lifetimes; merging them risked each overwriting the other. |
| Esc is caught on `window` in the capture phase with `stopImmediatePropagation`. | Marinara's menus and overlays swallow keys; calibration needs ↑/↓ and Esc to win. |
| Anything the user has picked but not confirmed must survive a panel rebuild (`ui.picked`). | `ui.refresh()` is called from about 32 places. |

## Process decisions
- Ask "merge to main now / leave open" at the end of every build; wait for green CI first; never merge without a yes.
- Rebuild `dist/marinara` and the release zips whenever a zipped file changes, and delete the superseded zip; run the whole
  CI list locally. (A stale zip once failed CI and produced a run of failure emails to the user, PR #26.)
- Say plainly what was not tested here and ask the user to report the first real run.
- Do not claim a cause that was only a guess. (The 401 in 0.17.4 was first explained as "LM Studio's auth setting is on";
  the real cause was the wrong port, see CONTEXT.md. The key prompt is still useful and harmless.)
