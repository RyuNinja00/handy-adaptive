# Handy Adaptive handoff

**25 December 2026 · v0.25.0 development branch · Windows trainer and extensions**

## Current downloads

| Installation | Package and next step |
| --- | --- |
| Marinara | [Handy Adaptive ZIP](../dist/handy-adaptive-marinara.zip) · [Install](MARINARA.md#step-2-import-the-extension) or [update in place](MARINARA.md#updating). Approve the fingerprint and reload all tabs. |
| SillyTavern | [Extension and full trainer](../dist/handy-adaptive-v0.25.0.zip) · [Install the extension](../README.md#install-sillytavern). |
| Windows trainer | [Trainer ZIP](../dist/handy-adaptive-trainer.zip) · [Keep your existing training data](#start-here). |
| Optional trainer on Unraid | [Trainer installation](DOCKER.md) · This container is independent of Chroma’s photo worker. |

### Development branch

`dev/trainer-learning-025` starts at [c1dd461](https://github.com/RyuNinja00/handy-adaptive/commit/c1dd46167a98438fa39234a7f5c628c130b4a44f) on the 0.24.0 development line. See [the upgrade guide](../TRAINING.md#personal-classifier) and [behavior and rollback](BEHAVIOR.md). Start with a cache-only build. The desktop worker needs NumPy and reuses the existing specialist weights for optional local embeddings. The launcher stays standard-library-only. Never publish owner caches. Run the personal tests with NumPy installed. The browser fixture checks 62 recoveries among 168 intervals and verifies that the preview does not overwrite the library.

This branch also incorporates the [0.24.1 v3 calibration fix](https://github.com/RyuNinja00/handy-adaptive/commit/df6a2639a8736f5ead270b76ef59f0936d606838) from main. The 0.25.0 comparison leaves those extension behaviors and the upstream preservation lock unchanged.

### What reached main

The [predictive update](https://github.com/RyuNinja00/handy-adaptive/commit/733a351) and [V2 changes](https://github.com/RyuNinja00/handy-adaptive/commit/3217b29) are already included. The [integration fixes](https://github.com/RyuNinja00/handy-adaptive/commit/1675a85) cover chat isolation, profile imports, pacing, cleanup and the image bridge. Do not reapply the patches. Under **Learned taste**, open **Taste, Character & Signature Inspector** to review preferences. **Predictive pacing** is off by default. [Behavior and rollback](BEHAVIOR.md#v2-integration-checks)

[PR #41](https://github.com/RyuNinja00/handy-adaptive/pull/41) brought the picture coordination changes to [main](https://github.com/RyuNinja00/handy-adaptive/commit/30109e65554a2ede1ada70a5137251f411c11db4). Several 0.23.0 builds existed. Version 0.23.1 gives these downloads distinct version labels and current guides. The runtime logic matches #41. No retraining or data migration is needed.

### Chroma Likeness

Handy works independently. With [Chroma client server.40 and worker 0.13.2](https://github.com/RyuNinja00/chroma-likeness/blob/main/HANDOFF.md#handy-adaptive-compatibility-in-worker-0132), keep the approved Chroma client and upgrade an older worker in place. The [setup guide](MARINARA.md#using-handy-with-chroma-likeness) covers browser and Docker modes. The worker reads picture status from the saved reply. Handy requires an open browser for its own actions. No direct connection between the extensions is needed.

If a picture is missing or appears twice, check the Handy panel, Chroma Activity log and Gallery before retrying. Capture the installed versions, chat mode and order of events without sharing prompts or secrets. The two services can still overlap during a reconnect. [Run the combined tests](BEHAVIOR.md#marinara-coexistence-with-chroma-likeness) with both repositories checked out side by side.

## Trainer objective

The objective is to reduce the number of intervals the owner needs to review while preserving the full adult use case, custom labels, user control and playback behavior. The next milestone is a measured improvement on unseen source videos. More exported motion alone cannot establish that.

## Start here

- [Download the Windows trainer](../dist/handy-adaptive-trainer.zip) while signed in. Close the old launcher, back up the installation and copy the extracted **Handy Trainer** contents into the existing folder alongside **Start Trainer.bat**. Keep `handy_cache`, `.hybrid`, profiles, labels and prior libraries. A second nested installation can look like lost training.
- Open **Start Trainer.bat** on the Windows PC and confirm 0.25.0. Keep the launcher open. Local folders, mapped drives and UNC paths are supported. Use **Check folder** before running a batch. Reconnect the share in Explorer if needed.
- **Existing training** — Go straight to step 4. Save any review edits, select **Adaptive matching** and click **Build adaptive library**. This experiment is off by default. It uses the installed local classifier. LM Studio can be off. Keep original media accessible for missing features. A populated cache avoids repeated work. If only one video has checks, short gaps can still qualify. General visual corrections need evidence from more videos.
- **New pairs** — Run a vision model in LM Studio. Check Developer → Status → Running and the local OpenAI-compatible API on port 1234. The internal llama.cpp port can give a misleading 401. Check `/v1/models` at the server's displayed address. Use the session key prompt if required. Choose the parent folder, start training and use the same settings to resume. Four frames, 3-second windows, CPU classifier, mirror evaluation on and the fast visual shortcut off are the comparison baseline. Qwen3 VL 8B has been used locally. Current hardware is a 12 GB RTX 4070 Ti with 32 GB RAM. Keep GPU room for the vision model.
- **Review efficiently** — Use **Suggested checks** after an adaptive build or **Quick review** within a video. Watch before confirming or correcting. Include ordinary correct examples as well as errors. Save before closing a review tab. Repeat across unrelated videos for each label. Build again after a batch. The trainer never treats an automatic decision as a manual vote.
- **Use the result** — Select **Show in folder** and import the chosen JSON through Handy Adaptive in Marinara. A trainer-only update can keep the existing extension. The desktop exports use the entire installation cache, including usable portions of partial analyses. Approval to update GitHub does not imply a live install, hardware test or deployment.

See [TRAINING.md](../TRAINING.md) for detailed controls, [the user guide](USER_GUIDE.md) for playback and [Marinara setup](MARINARA.md) for a fresh installation. The repository is authoritative if external notes differ.

## Which action does what?

| Action | What changes | When to use it |
|---|---|---|
| Save in Review labels | Writes checked labels, updates the analysis and fits personal suggestions | After each batch. Uncheck or correct a row and save to remove or replace its vote. |
| Fill missing examples | Backfills local descriptors for the smaller suggestion model | Optional after upgrading. Refinement collects the features it needs itself. |
| Use saved contact evidence | Locally resolves certain unknowns as `oral_unspecified` in one analysis | Only if a broad label is useful. This was called Recover saved labels. It cannot restore deleted checks. |
| Retry unknowns in LM Studio | Reads different timestamps for one video's unresolved automatic intervals | Try before broad recovery if subtype matters. It skips valid repeats at identical settings. It clears learned prompt hints and skips the personal shortcut. |
| Recheck finished pairs | Revisits completed files while preserving checks | Use when settings or inputs change. Valid cached predictions may be reused. |
| Compare models on checked labels | Runs fresh model inference on eligible checked intervals | Evaluates the initial, hybrid and optional consensus paths. It does not train a model. |
| Standard build | `motion_library.json` | Baseline using saved labels and the normal acceptance rules. |
| Build consensus library | `motion_library.consensus.json` | Uses cached evidence. Enabling consensus during training can also request extra frames from the configured provider. |
| Refine from saved labels | `motion_library.refined.json` | v0.22 prototype and nearest-example refinement with consensus. |
| Build adaptive library | `motion_library.adaptive.json` | v0.23 per-source neighbors, specific correction pairs, short gaps, held-out audit and review links. Includes saved consensus. |

Save and close the review tab before retrying or recovering a video. Reopen it afterward and check **Why?** and **Unknown only**. A retry uses the selected model and may send extra frames. Building from cached consensus alone runs offline.

**Rollback** — Reimport the last preferred library. Builds stage complete JSON before replacement and keep one `.previous` copy per destination. Copy it to a fresh .json name before importing. The first recovery or retry creates an `.analysis.json.before-retry` backup. Those tools edit the saved analysis. Refined and adaptive exports leave analyses unchanged. Back up before restoring a cache so newer manual work is retained.

## What changed and why

| Milestone | Implementation and reasons |
|---|---|
| v0.17.4 through v0.20.1 · `8d3f3cc` | Windows desktop launch, network folders, resumable hybrid analysis, local classifier, contact-first verification, focused depth and posture checks, personal visual memory and broad suggestions. Earlier review saves could shift intervals. Exact timing and manual boundaries now matter when deciding whether older predictions are usable. |
| [#34](https://github.com/RyuNinja00/handy-adaptive/pull/34) · v0.21.0 · `784693c` | Development contract and preservation checks came first. Added separate consensus export, blind second reads for selected conflicts and paired scoring. The simulation now samples HSP ramp velocity every 10 ms instead of reporting a placeholder zero. Runtime motion code stayed unchanged. |
| [#35](https://github.com/RyuNinja00/handy-adaptive/pull/35) · v0.22.0 · `cbf9374` | Refine directly from checks, revisit known automatic answers, show per-label evidence, introduce Quick review, clarify old button names, improve benchmark media lookup and report missing inputs. |
| [#36](https://github.com/RyuNinja00/handy-adaptive/pull/36) · v0.23.0 · `0b7588a` | Add optional source-balanced matching to catch minority camera views and test corrections separately for each original and proposed label. Add nested evaluation, short-gap recovery and links to suggested checks. |
| [#38](https://github.com/RyuNinja00/handy-adaptive/pull/38) · main integration | Brings in the full trainer lineage. Preserves the cost controls and browser cache from #37 and adds Windows archive startup and network-folder tests. Review the ancestry before attempting any older branch merge. |

### How learning works

1. **Visual memory** in `trainer/visual.py` stores 2,048-bit signatures locally in `handy_cache/visual.sqlite3`. The model fits prototypes and retrieves neighbors from actual checks. Neither Qwen nor DINOv3 weights change. Review uses up to 24 examples per label and video, eight for legacy analyses, and up to 256 nearest examples per label. Same-video suggestions are useful during review. They cannot demonstrate generalization.
2. **Fast routing** can skip LM Studio for handjob and footjob only after at least 30 strong held-out predictions across three sources at 97% precision. It also requires support from other sources and unanimous specialist evidence. This setting is separate from refinement. Other and custom categories remain available through the regular pipeline.
3. **Consensus** requires valid, current unresolved evidence, four agreeing specialist votes and a median winner score of at least 0.90. Broad contact can survive disputed depth or posture. For selected conflicts a shifted four-frame pass hides the initial answer, rejects changes and records evidence with version, timing and vision key. Added phrases get content-derived ID suffixes. Known and manual labels are preserved.
4. **Personal refinement** in `trainer/refine.py` uses up to 96 checked intervals per label per video. It groups duplicate paths, script fingerprints and known media identities transitively. The visual classifier excludes the target group. Label qualification requires at least 20 distinct 12-second blocks across three sources at 95% observed precision. Replacing a known answer needs at least five winning disagreements on two sources and no observed losses. In v0.22 those wins can pool different original labels.
5. **Adaptive matching** in `trainer/adaptive.py` uses the nearest example per source. Two sources must be within 22% bit distance, with the nearest rival at least six percentage points farther away than the second match. Calibration tries stricter margins. The 20-block, three-source and 95% rules still apply. A block fails on any accepted error for the label, and each contributing source needs at least 90% precision. Replacement evidence is specific to each old → new pair. These thresholds are heuristics. Actual accuracy needs independent measurement.
6. **Short gaps** can be filled even within one reviewed video. A 2–3.1 second unknown needs two immediately adjacent matching manual checks, close signatures on both sides, four matching contact observations and unanimous specialist support. Subtype and change checks still apply. One automatic prediction cannot seed the next.
7. **Review queues** — Quick review selects up to 12 spaced rows per video. Adaptive Suggested checks offers up to 12 across the cache, at most three per analysis. It prioritizes conflicts and avoids similar or adjacent samples within a file. It is a snapshot. Save and rebuild to refresh it.

Keep `handy_cache/refinement.json` and `handy_cache/adaptive.json` private. They record decisions, timing and source names. The export omits the queue and individual decision log but can still contain source identifiers in motif IDs. Never publish owner media, analysis caches, keys, profiles, device identifiers or the application ID.

## Findings and limits of the evidence

### Saved-analysis replay

The original sample contained four analyses and 1,960 intervals. One source was incomplete. All 405 manual intervals were concentrated in one file. All 691 intervals in that file had provisional prior predictions. Keep the human labels. Exclude stale machine answers from paired evaluation. There is no reliable reconstruction of the old boundaries from that cache alone.

| Scope | Standard motion | Consensus motion | Added time | Retained phrases |
|---|---:|---:|---:|---:|
| All four analyses | 41m 02s | 49m 39s | 8m 37s | 311 → 330 |
| Three finished analyses | 32m 35s | 38m 36s | 6m 01s | 265 → 284 |

- These rounded totals measure usable motion under the standard export settings. The roughly 21% gain on all four files is **coverage**. It cannot establish classification accuracy. Of 185 eligible windows, 151 concerned depth and 34 concerned posture. Short or unusable segments can be excluded later.
- The broader review queue had 151 depth, 40 posture and 178 mixed-contact candidates. The export is deliberately more selective. Of 377 current unresolved intervals with insufficient or conflicting contact evidence, 109 had four identical tokens that disagreed with the candidate. Agreement among frames does not tell us which interpretation was right. No blind human answers were available.
- Removing one source removed three position categories from the baseline export. Removing another lost the only example source for a fourth category. More checks from one clip cannot compensate for missing source diversity.
- Replaying the packaged v0.23.0 trainer reproduced the v0.22.0 standard and consensus results after ignoring creation time. Without the owner's original videos and visual database, 244 selected descriptors were unavailable. The personal and adaptive builds retained consensus output and left the analysis files unchanged. The independent audit had zero scoreable examples. Do not report this as zero accuracy.
- A synthetic test with a frequent view and a minority view exposed a weakness in one global prototype. The source-neighbor method recognized the minority cluster and abstained when a rival example was close. A separate synthetic stress run matched 400 of 400 generated queries versus 200 matches and 200 abstentions for the prototype. This constructed case measures behavior on generated inputs only. Re-run the committed regression tests rather than assuming the same gain on footage.

### Accuracy and troubleshooting

- **No checked windows with available video** arose during use. A checked row needs an eligible label, motion features, at least 0.6 seconds and an accessible original video for fresh benchmarking. Confirm the launcher is beside the intended cache. Verify playback in Review labels and try the exact media folder. The benchmark now also searches nested folders for a unique original filename plus matching script fingerprint. The direct saved path and immediate-folder lookup take precedence. This fallback does not rewrite paths or reconnect every other tool. Retry still needs the original path.
- **Three scores answer different questions.** Review suggestion accuracy scores held-out videos while excluding them from training. Save evaluates up to 12 folds with up to 96 test intervals each. Folds with fewer than two training classes are skipped. A missing suggestion counts as a miss. Compare models runs a fresh benchmark on checked media and can report exact labels, broader contact families, new decisions alone and anonymous per-source results. Adaptive matching uses a nested four-way split with at least four distinct checked groups and usable earlier answers. Outer test sources are excluded from both fitting and threshold selection. It reports fixes, losses, changes and unresolved rows for visual rules only. It excludes gap filling and does not score the whole exported library.
- Calibration has bounded samples and checked examples can overrepresent difficult cases. Proximity in time can make repeated examples look independent. Preserve abstentions, false positives and source counts, and check minority classes separately. A high model confidence field is not measured precision.
- A synthetic timing fixture with a flat three-second hold between two moves produced 100% pause time but nonzero motion statistics from neighboring points. Trace `window_features` versus clipped `motion_points` before changing timing. Add a fixture for exact endpoints and near-boundary holds.
- A hypothetical rebuild accepting all broad suggestions reused 273 phrase IDs. Three of those IDs retained their label while their stroke sequences changed. This was a counterfactual test in a temporary copy. The newer automatic suffix helps distinguish new inferred phrases. Earlier manual resegmentation and adjoining accepted phrases still deserve regression tests.
- In a seeded simulation of 9,000 negative ratings per setting, 3,493 of 5,969 ratings during an active phrase also touched multiple phrase IDs with ornaments off. With ornaments on it was 3,850 of 6,089. The default `creditMotifs` window is eight seconds. Edge and finish use longer windows. This demonstrates broad credit assignment. Neither user intent nor a device fault can be inferred. A separate reinforcement probe showed repeated small positive events can move a previously negative score above zero. Evaluate deliberate versus implicit feedback separately.

## Prioritized next work

1. **Measure on representative unseen videos.** Gather varied sources per label, including routine correct predictions and rare angles. Hold back entire new sources from tuning. A useful diagnostic is 10 accepted and 10 unresolved intervals per video, separated by at least 20 seconds within each group. Record the visible label before showing the machine answer. Mark cuts and genuinely unjudgeable cases. This deliberately balanced diagnostic needs a second representative sample for population accuracy. Report exact and broad precision, recall, abstention rate, false corrections and review minutes per hour of footage.
2. **Make every action find the same media.** Unify benchmark, review, backfill and retry resolution. Require unambiguous media identity for moved files and expose missing, inaccessible, changed and duplicate paths separately. Test a disconnected share, a renamed file, two identical basenames and a replacement at the original path. Never silently bind old checks to new video.
3. **Evaluate questionable predictions without reinforcing errors.** Test verified corrections by old and new label, not pooled across unrelated confusions. Compare a blind shifted-frame retry with an optional second personal opinion. Keep the first answer and independent evidence. Validate gap filling and short transitions separately. Test four-frame versus denser sampling on ambiguous intervals before increasing normal inference cost.
4. **Make progress measurable over time.** Add versioned local reports for identical sample IDs, confidence calibration, label confusion counts, source coverage, changes reversed and operator time. Compare the standard, consensus, refined and adaptive results on the same rows. Keep a candidate in a separate file if it increases accepted errors. Consider a lightweight learned visual head only after this baseline exists. GPU training and Qwen fine-tuning have not been implemented.
5. **Improve review efficiency.** Measure whether suggested checks reduce repeat work. Consider deduplication across files, one-click jump to the next unresolved disagreement and a review history with undo. Refresh the queue after checks so stale suggestions cannot be mistaken for current decisions.
6. **Investigate playback separately.** Compare the eight-second window with time-weighted or reaction-delay-aware credit in simulation. Preserve explicit rejections and distinguish transition, ornament and phrase feedback. Verify motif identity after splits and merges. Obtain approval before changing playback or device limits.
7. **Operational backlog.** Add an optional redacted rotating training log. Validate real Windows network paths and LM Studio authentication, full Unraid install and resume, phone sleep and reconnect, and simultaneous Marinara picture handling. Investigate container UI metadata, authenticated remote access and image distribution only if needed. Keep CLI single-folder behavior documented. UTF-8 BOM handling in `load_funscript` is already present.

## Developer checklist

Read [AGENTS.md](../AGENTS.md), [behavior review](BEHAVIOR.md), [context](CONTEXT.md) and [decisions](DECISIONS.md). Older setup notes are historical. Start from current main on a topic branch. Preserve the app's category range, custom descriptions, provider choices, model settings, manual edits, ratings and existing cache formats. Do not introduce silent prompt changes, content filters, category remaps or provider switches. Describe any intentional behavior change and obtain owner approval for protected changes.

`tests/preservation.py` checks source signatures, model requests, category round trips and manual override precedence. A deliberate refusal inserted into a temporary parser copy was detected. The lock is a regression alarm. It cannot catch every wrapper or new call site. Inspect new paths in review. Never regenerate the lock to hide a failure.

```sh
python3 tests/preservation.py
python3 tests/trainer_consensus.py
python3 tests/trainer_refine.py
python3 tests/trainer_adaptive.py
python3 scripts/package-release.py --check
npm test
node --check image-bridge/server.mjs
git diff --exit-code -- dist/marinara
```

Use Node 22, Python 3.12, FFmpeg and both the Python and Node Playwright Chromium installations for the full suite. If a local browser is unavailable, record the limitation and inspect GitHub Actions. The tests use mock providers, CPU fixtures, simulated device behavior and packaged browser flows. They do not establish performance on the owner’s hardware. If a picture-settings check times out, record which status was visible and rerun the combined suite.

For downloadable changes, update versions in both manifests (`manifest.json` and `package.json`), README, user guide, desktop header and launcher notes. Run `node scripts/build-marinara.mjs` and `python3 scripts/package-release.py`. Remove the superseded versioned ZIP from the release tree and verify all three archives. Open a pull request and inspect both jobs. Retain the #37 main-only push trigger, pull-request coverage, documentation exclusions, cancellation of superseded runs and Playwright cache. Documentation-only changes may have no workflow run.

### Release verification

For 0.25.0, the package checker compares each archive member with its source. The [Chroma worker checks](https://github.com/RyuNinja00/chroma-likeness/actions/runs/50960702973) cover worker 0.13.2. To verify these versions together, use the two environment variables in [the integration test instructions](BEHAVIOR.md#marinara-coexistence-with-chroma-likeness) and confirm the browser log names worker 0.13.2. No live install or device test was performed.

[PR #38](https://github.com/RyuNinja00/handy-adaptive/pull/38) merged to main as [`5916d5a`](https://github.com/RyuNinja00/handy-adaptive/commit/5916d5a0ff8a89b3490c5a38b714aae1b6559b45). [Windows startup and Linux verification](https://github.com/RyuNinja00/handy-adaptive/actions/runs/50891208376) both passed on the combined pull request. The merge includes the commits from #34, #35 and #36. Those earlier pull requests targeted intermediate branches. Their work is already on main. Relative to the v0.23.0 feature tip, the integration changed only the GitHub Actions workflow.

The trainer archive is the Windows download. The Marinara archive is for the extension. The versioned archive is the full release. Compare the matching SHA-256 value with `Get-FileHash .\handy-adaptive-trainer.zip -Algorithm SHA256` in PowerShell, substituting the downloaded filename as needed.

```text
cd991fac6d3e6219b05694b4d6e104d43be45c3dcd369c9192b4540389083677  dist/handy-adaptive-marinara.zip
452b927be4ca40d0da11fb040c033e625e38f6cad08987dbebcd1cde49680b80  dist/handy-adaptive-trainer.zip
f697632886e0c4fa09f294b11d19e4569784e970016db002cfdf02046fa66859  dist/handy-adaptive-v0.25.0.zip
```

For an extension update, import the new archive, approve it and reload the tab. For an existing Unraid installation, the earlier update command is `sh /mnt/user/appdata/handy-trainer/install.sh` if that is the configured path. Do not run deployment commands without separate authorization.

## Earlier milestones

- #23–27 added Docker training, pause and resume, finished-only container export, validation fixes, archive checks and handling for repeated model failures. Model refusal reporting prevents wasted runs. Keep it distinct from application-level content policy.
- #28 improved interrupted replies and the one-picture handshake with Likeness. #29 added the Unraid installer. #30 added recursive guided pairing and unpaired-file reporting. #31 handled Windows FFmpeg decoding and skipped redundant length checks. #32 improved model-server address and API key handling. #33 added project context and handoff documents.
- Real use exposed issues missed by earlier mock tests, including Windows encoding, API authentication and confusion between LM Studio ports. Verify actual use before treating operational issues as closed. The Windows trainer delivers the desktop refinement UI. Docker and CLI workflows do not automatically gain every desktop option.
- Retain the earlier cross-project findings. A temporary combined test covered Likeness 4.4.4 and Handy 0.17.1. The current cross-project checks are in `tests/marinara_e2e.mjs`. Check the Handy panel and Likeness Activity log during troubleshooting. A previous picture-settings timeout passed four clean reruns.
- For model troubleshooting, record the vision model build, image token budget, sampling and model-server settings before comparing output. The earlier 1,024-image-token suggestion is an unverified server-side experiment. Where supported, compare it on identical held-out samples. Do not change defaults based on that suggestion alone.
