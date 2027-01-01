# Behavior review

## 0.28.0 opt-in sequence recovery

Built from dev/trainer-recovery-027. Both new modes work only on unknowns. Previous modes remain selectable. The original analysis, manual reviews, category definitions, model weights, provider settings and physical controls are unchanged.

- Seven-window context uses original model observations only. It stops at a gap, hold, invalid answer or recorded activity switch. A strong opposing immediate neighbor blocks a sequence decision.
- A separate binary ridge classifier uses equally weighted recording and label groups, original depth observations, absolute and normalized script motion. It can disagree or abstain. An oral inference needs direct focused evidence and motion support. A conflicting depth vote prioritizes manual review over a new verification request.
- Channel weights come from source-excluded predictions with a neutral prior and one outcome per twelve-second block. A single wrong observation fails its block. Calibration requires at least ten error-free blocks on previously unknown checks across two or more recordings for each route, plus support for the specific label in two recordings. A wrong outer decision disables that route. The displayed replay precedes that veto and the final nearby-check veto.
- Same-video retrieval uses two distinct blocks of manually checked visual matches. The entire target block plus six seconds on each side is excluded. Global models exclude the entire test source group. A rejected first read that contradicts its own contact tokens can be corrected for posture only with supporting specialist, strong global and local or temporal evidence. A focused posture conflict, valid opposing contact decision, changed activity or second read cannot use that exception. Local retrieval is a personalized test, so coverage does not generalize to unchecked videos.
- Local verification reuses exact media/model/settings matches across 0.27 and 0.28. Incomplete reads can retry once on shifted frames. The retry receives no proposed label. Real disagreements, unavailable media and retry outcomes are counted separately. The fresh-read gate and blind spot checks stay in effect.
- Sampling reserves up to one fifth of ordinary slots for recovered motion when space permits. Verified patterns get priority, then source diversity and motion variation. Positive ratings and finishers are protected. Rejected phrases stay excluded. The report shows usable and retained counts by category.
- Offline regression runs in a temporary copy. The local export tool writes only allowlisted evidence and derived features. Generated test fixtures cover cache overlays, timing isolation, disagreement, stop behavior, review and publication. No private examples are bundled.

Save to motion_library.personal-028.json after review. Roll back by importing an earlier library and selecting its evidence option. New reports, staged files and verification entries use the 028 suffix. Keep the original cache and .hybrid directory.

## 0.27.0 opt-in unknown recovery

- Built on dev/trainer-learning-026. Strict and Corroborated still use their original modes, reports and outputs. No changes to device controls, provider defaults, prompts, specialist weights, private environment or analysis schemas.
- Both new modes leave known predictions alone. They retain 0.26 fills and add an offline rule calibrated only on previously unknown, manually checked rich intervals. A fixed score of at least 0.55 and gap of 0.30 must agree with contact, specialist, motion and subtype evidence. One observed matching pose can qualify with hidden views. An isolated near-base observation requires corroborating original and recomputed script evidence. Mixed observations cannot pass offline. A strict majority with a minority depth reading may receive a fresh blind check. Opposing postures and contacts still require review. An error in the outer audit vetoes that category for the new offline rule. The audit displays pre-veto results. No inference becomes a training label.
- Validation needs ten error-free 12-second blocks per category, including two blocks from each of two independent source groups. Replays keep aliases together. The paired audit uses outer recordings excluded from fitting and rule selection, before same-video vetoes and sampling. It reports abstentions and errors separately. Its population changes as checks change. The frozen 0.25/0.26 proposal comparison is unchanged.
- Optional verification is restricted to strong remaining unknowns for direct-qualified categories. The local retry uses shifted frames and a blind model prompt. Verify requires a matching label with confidence at least 0.75 and full direct evidence. Unknowns, conflicts and incomplete reads remain unresolved. Verification tries up to 12 candidate checks per category from source-excluded proposals and rejects the verification route on any false confirmation. This is a spot check, not independent validation. With no comparable examples the full direct checks still apply. Verification results are listed separately from the offline audit. Cached reads are keyed by model, media, script points, timing and analysis settings.
- Step 4 stages private 027 reports and a separate preview. Only an explicit save publishes motion_library.personal-027.json. Manual labels, original analyses and prior version exports remain intact. Roll back by importing an earlier export or choosing the legacy modes. Preserve handy_cache and .hybrid when overlaying or restoring program files.

## 0.26.0 preview and separate export

Based on dev/trainer-learning-025 at 904eb20. The new path is opt-in. Original analysis prompts, category registry, device commands, stop handling, weights, legacy personal builder and preservation checks are unchanged.

- 0.26 uses all usable, deduplicated manual rows in its full fit. Conflicting aliases and missing features are excluded. A weighted ridge solve dampens repeated source/class pairs and switches to feature space for large sets. Coarse group scores select oral, position or an independent label, then the best subtype must also beat its individual competitors. Custom labels retain their exact names. No predictions are added to the training set.
- Fixed comparison freezes feature, label, recording and interval identities locally. Both heads run on the same original rows and folds. Changed checks or alias assignments disable comparison. This measures the heads before export checks. The separate current-data audit excludes whole recordings from both fitting and calibration. It evaluates cross-video rules on checks with usable earlier predictions, prior to local vetoes and motif selection. Sparse evidence and unusually difficult reviewed material can skew scores.
- Strict uses per-category score margins, minimum support and validation for specific replacement pairs. Corroborated mode can fill an unknown on a 2–5 second rich interval only with compatible local evidence, specialist support and a separate margin validated on at least ten error-free held-out blocks with two blocks in each of two recordings. A sparse pose also needs an observed matching view and two matching original neighbors. Neighbor checks stop at cuts, gaps, holds and provisional evidence. Contradictions, unverified chest contact and uncertain oral depth cannot be overridden. The earlier independent gap rule remains in 0.25.
- The private 0.26 report and review logs split export proposals, vetoes and review suggestions. The review queue prioritizes recurring mistakes, disagreements and categories near qualification. Only approved in-memory intervals can pass the secondary export check. No filename or timestamps from the review queue enter the exported refinement summary. Keep the cache private.
- Preview stages a candidate under handy_cache. A digest and current input checks protect publication. Save writes a separate library with one prior backup. Preview or background suggestions never modify labels. Run the earlier 0.25 builder to switch suggestions back. To revert the application, restore the original program files and use the old library, retaining the updated cache.
- Use device verifies the selected runtime in a private subprocess before replacing the marker. No package installation occurs. A CPU package cannot supply CUDA. Use Install / repair for actual package changes.

## 0.25.0 personal classifier

Base [c1dd461](https://github.com/RyuNinja00/handy-adaptive/commit/c1dd46167a98438fa39234a7f5c628c130b4a44f). The new desktop button runs a separate, local worker. Existing analysis, provider requests, standard exports, classifier weights, device commands and preservation lock remain unchanged. No background pass starts until a personal build opts into refresh. See [operating steps](../TRAINING.md#personal-classifier).

- `personal.py` fits multiclass ridge weights in memory from manual checks only. Group by script, media and path aliases. Drop conflicting checked bounds. Sample up to 128 checks per label and analysis, then balance the solve by source and label, up to 1,024 rows. Unchecking a row removes its training vote on refit. Ordinary predictions never become training targets. Cached descriptors and optional 2,304-component float16 embeddings occupy separate tables. The dense pass pools four normalized frozen-backbone vectors, plus a signed late-versus-early difference. Motion and model observations in adjacent intervals provide context except across gaps, holds or recorded changes. Hidden cuts can remain.
- Review can use close same-video checks or the full model. Export proposals use a model excluding the target source group. A contrary local suggestion can veto a change. The previous two-sided gap rule is independent and uses compact descriptors. Contact, depth, pose, transition and verification constraints still apply. Saved consensus remains part of the personal build. Existing checked labels retain priority.
- Per-label calibration tests score margins 0.12, 0.20, 0.30, 0.45 and 0.60, requiring a leading score of 0.35, ten distinct 12-second blocks, two sources with at least two blocks each, 95% correct overall and 90% per source. Any mistake fails that block. Changing a known label also requires five error-free blocks of that correction across two sources. These are decision thresholds, not probabilities. With three or more checked source groups the nested audit holds out the test group from fitting and threshold selection. It scores cross-video rules before local vetoes, gap handling, consensus and motif selection. It reports changed errors, lost correct predictions, gains and abstentions separately. It cannot measure future accuracy on a biased review sample.
- `desktop.py` coalesces review saves and refreshes cached suggestions in a private child. The refresh reads no video, writes no motion library and publishes only if the analysis snapshot still matches. Rebuild after edits. The new private logs and feature table should stay with the cache. The normal export contains aggregate diagnostics and the existing motion data. A file size and modification time stamp detects ordinary cache changes, not a replacement preserving both.
- `trainer.py` records retry batches for new runs. `review.html` isolates recovered rows, tracks checked progress, limits keyboard navigation and optionally skips nonmatching playback. Older recoveries are pooled because earlier versions lack batch IDs. Model guesses still marked unknown are excluded. The playback server handles local aborts during header and data writes. Disk and media resolution errors remain visible.
- For rollback exit the trainer, restore the previous installation and untouched cache, and reimport the earlier library. For side-by-side evaluation use a duplicate cache and the same checked intervals. Install NumPy in the test environment before running `npm test`. The standalone launcher still works without it. Synthetic checks validate behavior, not accuracy on private footage.

## 0.24.1 calibration feedback

On [0.24.0](https://github.com/RyuNinja00/handy-adaptive/commit/c1dd46167a98438fa39234a7f5c628c130b4a44f), two successful ten-point jogs could trigger the stuck warning. The check compared changes in [API v3 relative position](https://devs.handyfeeling.com/apis/handy-rest-v3/) directly to a 0.5 percentage point threshold. For example, readings of 0.50, 0.40 and 0.30 produced two changes of only 0.10.

The check now converts fractional v3 readings to percentage points. It leaves millimeters and v2 readings unscaled and starts a fresh comparison if the reporting unit changes. This can delay a warning until two comparable moves are available. Invalid readings have no vote. The raw position accessor, outgoing commands, stored calibration, speed, travel limits and STOP behavior are unchanged. Only the approved `index.js` entry in the preservation file changed.

The simulator exercises normal, missing, stationary, reversed and mixed-unit reports. The Marinara browser test uses a local mock that supplies both fractional and absolute positions and simulates a stall. Hardware verification remains separate. To roll back, [reimport the previous Marinara ZIP](https://github.com/RyuNinja00/handy-adaptive/blob/c1dd46167a98438fa39234a7f5c628c130b4a44f/dist/handy-adaptive-marinara.zip) as an update, approve the fingerprint and reload all tabs. The earlier false warning can return.

## 0.24.0 development comparison

Base [af05ceb](https://github.com/RyuNinja00/handy-adaptive/commit/af05ceb9a75b396aab9b6dd2c28b8efa555058a7). Install the development build separately and use a copy of the cache. No data is migrated in bulk. The existing provider, prompts, built-in labels, specialist weights, stop commands, speed and stroke limits are unchanged.

### Trainer

- New analyses and active retries store a path-independent content sample (size plus five evenly distributed 64 KiB blocks, or the full contents for small files). A change outside those samples can go undetected. Older path-bound visual IDs use the saved path with the candidate’s metadata. Legacy IDs cannot establish byte identity. An old record without any media ID can only be matched after a move by name and script. Keep the originals.
- A selected folder reaches review, benchmark, learning, retry and refinement. Moves require a matching script. Ambiguous copies stay unresolved. The original visual ID remains the cache key. A moved copy that also changed its timestamp requires a previously saved sample or a new analysis in a separate cache. Selecting a folder for review does not change every saved path.
- Review can show a proposed label for a single gap between matching checked or high-confidence neighbors. Suggestions cannot teach other rows. Manually checking and saving remains the only way they become training data.
- Both refinement modes check proposed labels against contact, the specialist and relevant focused evidence before export. An unsupported proposal leaves the original row in place. Explicit manual labels win. Failed proposals appear in the local `blocked` list, outside the exported report. This can reduce apparent coverage. The adaptive diagnostic reports per-label precision and recall for the visual rules, before final evidence checks or gap filling.
- Adaptive gap filling may use oral subtypes only with matching contact, adequate focused evidence, two neighboring human checks, strong specialist support and close descriptors. Deep labels also need the saved low-point or hold evidence. Automatic consensus can request a second read on an even contact split. Retrying remaining unknowns can preserve a broad oral label on two strong compatible reads. Versioned retry keys allow one fresh retry for previously attempted unknowns. Neither recovery assigns a specific depth from the script alone.
- The progress bar counts completed intervals. Additional consensus reads have a separate counter. The estimate includes cache hits and idle intervals. The `auto` failure limit defaults to three and can be changed or disabled. Invalid results remain retryable.

### Extension

- Act resolution normalizes case, spaces and hyphens and requires an exact key. Missing acts and blends warn and skip the command, leaving an already running motion unchanged. Stop retains priority. The separate reverse starter is an estimate. A custom library replaces the starters.
- Not this affects movement examples. Less of this act toggles a summary preference. Less of this scene targets the active visual focus. Historical ratings are preserved. The new summary setting defaults on for compatibility and can be switched off independently of pacing. The main instruction switch still controls all Handy prompt injection.
- Search and picture paths retain ordinary descriptors and fictional relationship words. Flagged queries are skipped in full. A named fictional adult speaker may be a picture subject. The previous 25-year floor is removed. Adult, consent, real-person and message ownership checks remain. No search or picture handling is used in frame classification.
- Only the latest picture connection test can update the test result. Failed chat snapshots produce a warning. Venice fallback to the configured new-image connection is opt-in for HTTP 402, 429 or 5xx. That fallback sends the written prompt without the reference. Provider rejections and unavailable snapshots are never treated as successful actions.

### Validation and rollback

The prior preservation check passed before editing. Four entries changed intentionally, covering the extension UI and feedback (`index.js`), matching and starter profiles (`synth.js`), host adapter (`marinara/st-compat.js`) and cache resolution (`trainer/visual.py`). The other 23 entries remain unchanged. Run `npm test` and `python scripts/package-release.py --check`. Test coverage includes false-positive reproductions, manual precedence, stale identities, mixed contact, cache hits, switched folders, browser review, exact playback and provider simulation.

For an A/B check, freeze the same copied cache and settings. Build standard first, then consensus. Save adaptive results separately. Compare accepted errors, missed cases and unresolved time by class on separate checked sources. More exported time alone cannot establish higher accuracy. Reinstall the base archives, restore the untouched cache and import the previous motion library to roll back. Revert the extension separately if comparing only the trainer.

## Baseline 8d3f3cc • 0.20.1
The preservation suite pins the extension, device controls, specialist, hybrid rules and the original trainer prompts, schema, acceptance and request functions. It exercises real parser and export paths using synthetic data. The release check independently compares shipped files with source. A changed lock requires a review of the exact diff and explicit owner approval. This is a regression alarm, not a permissions mechanism. Branch protection and required reviewers are repository settings.

For each change document affected paths, current/default behavior, optional behavior, data writes, network use, tests, rollback and remaining uncertainty. Review all new call sites and wrappers, including those outside protected functions. No application filter, provider change, hidden prompt or category restriction is authorized by a migration.

The HSP ramp simulation now samples simulated device position every 10 ms instead of substituting zero for its maximum speed. It must observe motion and remain under the same test limit. No change to runtime playback.

## 0.21.0 automatic consensus

Desktop and CLI consensus start off. The default library keeps the existing classification rules. Review can show a consensus reason, read ratings from both libraries and exclude stale predictions from disagreement statistics. The playback, device, category and original model request paths remain protected.

The optional export accepts only unresolved, valid hybrid results with four agreeing specialist votes and a median winner score of at least 0.90. This threshold is a heuristic. For depth or position disputes the focused observations and contacts must support the broad label. For selected conflicting contacts the online path checks four shifted samples with the same classifier and configured provider. It withholds the first decision. Disagreements stay unresolved. Additional requests can increase time and provider costs. The first prediction remains available. The optional second read is keyed to settings, media, interval and algorithm version. Ordinary training still writes its cache and preferences.

Build uses stored evidence, skips manual and known labels for recovery, and isolates new motion phrases with distinct IDs. Normal library limits and ratings still apply. Desktop writes motion_library.consensus.json with a one-step backup. Clear the checkbox to build normally or reimport the original library. No schema conversion or deletion is required.

Run python3 tests/preservation.py and python3 tests/trainer_consensus.py, then the full suite and archive check. The paired benchmark reports exact and parent accuracy on checked intervals, new predictions separately, and anonymous per-video results. Sampling is balanced by label up to the requested maximum. A repeated read by the same models can repeat their mistakes. A controlled benchmark with representative checked media is needed before changing defaults.

## 0.22.0 personal refinement

Explicit desktop action only. The separate motion_library.refined.json combines the saved consensus path with validated personal suggestions on unchecked intervals. Each run refits from the saved manual labels and leaves all analyses and earlier export types untouched. Reimport an earlier library to roll back. The derived visual SQLite cache and private handy_cache/refinement.json stay local. The report lists each auto change and its supporting label calibration. No training on pseudo-labels, model downloads, new inference provider or device changes in this action.

Quick review is an optional short list. The full review and bulk controls remain available outside filters. Compare models can now look in subdirectories for a unique same-name video with a matching script fingerprint when direct lookup fails. It continues to send benchmark frames to the selected server. No stored paths are rewritten.

Run tests/trainer_refine.py for grouping, held-out qualification, precedence, unknowns, changed media, interruption, repeatability, rollback, custom acts and cold starts. Scores use checked examples filtered by availability and bounded samples. Selection bias and correlated frames can make calibration optimistic. The conservative rules can leave many categories unqualified. See TRAINING.md for the controls and thresholds.

## 0.23.0 adaptive matching

This opt-in desktop action writes motion_library.adaptive.json and a private handy_cache/adaptive.json. The existing refinement action is still available. Both actions fill missing local visual features. No original labels are overwritten and no automatic output becomes a training target. Reimport a previous library to roll back.

The new matcher compares individual source examples, checks near rivals, and calibrates changes by original and proposed label. A single-gap rule requires matching adjacent manual checks and independent frame evidence. A nested holdout comparison evaluates only the visual rule against stored answers. The report separates errors introduced, errors fixed and abstentions. See TRAINING.md for sample limits and failure modes.

Run tests/trainer_adaptive.py for rare views, competing evidence, paired corrections, time-block errors, independent thresholds, gap guards, offline export and report separation. tests/desktop.py also exercises adaptive mode in the installed archive.

## 0.23.0+ predictive pattern learning, Marinara character mapping & media resolution

Affected paths: `synth.js`, `index.js`, `marinara/st-compat.js`, `trainer/trainer.py` (unlocked media-resolution helpers only), `trainer/refine.py`, `tests/predictive.test.mjs`, `tests/trainer_media.py`, `tests/preservation.json`. All locked trainer files, functions, and constants remain unchanged.

Old vs. new behavior:
- **Pattern credit & memory (`synth.js`, `index.js`)**: Previously, feedback applied uniform credit across an 8 s window, neutral settling could gradually drift negative scores upward, and motif scoring ignored session phase and under-weighted transition chains. Now, `creditWeight()` peaks around human reaction delay (~1.5 s) and decays smoothly so negative ratings avoid penalizing earlier phrases, active detail ornaments are isolated on negative ratings, `reinforce(..., { preserveNegative: true })` keeps rejected motifs below `-0.05` under neutral playback, `phaseBand()` (`low`/`mid`/`high`) feeds additive `profile.phaseMotifs` scores, `pickMotif()` boosts proven transitions (`2.4 * tk`) and untried liked-pair curiosity, and `profile.actTrans` tracks liked category progressions. All new profile fields are additive and backward-compatible with existing saved profiles.
- **Character mapping & signature moves (`index.js`, `marinara/st-compat.js`)**: Marinara's compatibility layer now declares `GROUP_MEMBER_DRAFTED`, emits it before `syncPrompt()` when a group speaker is identified on `/api/generate`, falls back to singular `chat.characterId` in `loadScene()`, refreshes the floating UI (`refreshUi()`) when chat scenes load, matches speakers by name or 1-on-1 fallback in `handOver()`, and flushes pending debounced settings on `visibilitychange`/`pagehide`. Signature moves now record their defining `motif` and `stats` (`uses`, `loves`, `edges`, `finishes`), channel that motif on playback (`preferMotif`), and surface both character-specific dislikes and a compact `PREDICTIVE TASTE:` brief in the AI prompt. Pattern tags under Firmware 4 (`hsp`) now preserve distinct depth/variation profiles across named patterns.
- **Unified trainer media resolution (`trainer/trainer.py`, `trainer/refine.py`)**: `resolve_media()` unifies path lookup and `visual_id` verification across `find_video()`, `benchmark_video()`, `retry_unknowns()`, and `Refiner.features()`, distinguishing `ok`, `missing`, `inaccessible`, `changed`, and `duplicate` without modifying stored analysis paths.

Data writes & network use: No new network endpoints, providers, or external requests. Additive keys (`phaseMotifs`, `actTrans`, favorite `motif`/`stats`) are stored in existing extension settings/profile storage. No trainer schema changes.

Validation & rollback: Verified with `python3 tests/preservation.py`, `python3 tests/trainer_consensus.py`, `python3 tests/trainer_refine.py`, `python3 tests/trainer_adaptive.py`, `python3 tests/trainer_hybrid.py`, `python3 tests/trainer_media.py`, `python3 scripts/package-release.py --check`, `node tests/device.sim.mjs`, `node tests/synth.test.mjs`, `node tests/markup.test.mjs`, `node tests/predictive.test.mjs`, and `node --check image-bridge/server.mjs`. Live Marinara Playwright browser e2e tests (`tests/marinara_e2e.mjs`) require a running Marinara instance and Playwright browser and should be run against a live Marinara server before merging. Roll back cleanly by reverting this topic branch (`git checkout main`) or reimporting an earlier release archive; saved profiles with the additive keys remain readable by v0.23.0.

## 0.23.0+ hardening, Taste Inspector, Predictive Pacing & Per-Character Evolution

Affected paths: `docker/Dockerfile`, `image-bridge/server.mjs`, `package.json`, `synth.js`, `index.js`, `style.css`, `marinara/st-compat.js`, `README.md`, `tests/predictive.test.mjs`, `tests/preservation.json`. All locked trainer files, functions, and constants remain unchanged.

Old vs. new behavior:
- **Hardening & bug fixes**:
  - `docker/Dockerfile` now copies the full `trainer/` directory (`COPY trainer/ /app/trainer/`) so `visual.py`, `hybrid.py`, `specialist.py`, `refine.py`, `adaptive.py`, and `desktop.py` are available inside Docker/Unraid containers.
  - `marinara/st-compat.js` clears stale `scene.characters` before `CHAT_CHANGED`, initializes `chars.current()` after `loadScene()`, takes message snapshots independently of prompt sync, and skips unverified turns if history is unavailable. Cleanup confirms each orphan and preserves other chats and books with extra entries.
  - `index.js` clears `chars.lastMove` on `CHAT_CHANGED`, scopes `creditSignature()` to the active character owner, revokes profile export blob URLs, and deep-guards profile import fields.
  - `image-bridge/server.mjs` exposes `X-Image-Source`, `X-Search-URL`, and `X-Matched-Query` via `Access-Control-Expose-Headers` and permits local/private LAN & Tailscale origins by default while blocking public web origins.
  - `package.json` wires `tests/trainer_media.py` and `tests/predictive.test.mjs` into `npm test`.
- **New features (1–3)**:
  - **Taste, Character & Signature Inspector (`index.js`, `style.css`)**: Collapsible inspector under *Learned taste* showing learned progressions, per-phase (`low`/`mid`/`high`) favorites, banned phrases with one-click unban, and character signature moves with stats and Play/Delete controls.
  - **Closed-loop Predictive Pacing (`index.js`)**: Opt-in setting (`predictivePacing: false` by default) that smoothly advances to the highest-scoring learned successor act (or refreshes phase phrasing) when an act plays past 90% of its learned `keptSec` without a new tag.
  - **Per-Character Phase Profiles & Evolving Signature Moves (`synth.js`, `index.js`)**: Each character stores additive `phaseMotifs` and `actTrans` blended into `pickMotif()` (`ownPhase`), and steering an active signature move gently adapts its saved `intent` (`evolveSignature`, 15% EMA).

Validation & rollback: Verified with `python3 tests/preservation.py`, all Python trainer suites, `python3 scripts/package-release.py --check`, `node tests/predictive.test.mjs`, `node tests/markup.test.mjs`, `node tests/synth.test.mjs`, `node tests/device.sim.mjs`, and `node --check image-bridge/server.mjs`. Roll back cleanly by reverting this branch; all new profile/character fields are additive and backward-compatible.


### V2 integration checks
Changing chats clears the previous act, phrase history and pacing timers so feedback cannot teach a transition across chats. Automatic shifts leave the idle deadline intact. Explicit durations, fresh commands, and wind-down take priority. Disable predictive pacing to return to manual progression. Forget learning clears the selected character’s phase and transition scores. Unban all resets rejection counts for banned phrases. Profile import validates scores and favorites before replacing stored preferences. The image bridge accepts localhost and private IP literals by default. Set HANDY_IMAGE_ORIGINS for specific named hosts.

Run npm test and python3 scripts/package-release.py --check. To roll back v2, restore the release from 733a351. Export preferences first. Deleted orphan books cannot be restored by reverting code.

### Marinara coexistence with Chroma Likeness

Previously picture generation could start before a marker arrived. Automatic repair could append a second picture. Handy now checks the original reply, active swipe and existing media, confirms its own drawing marker, and checks again on delivery and repair. Unconfirmed reservations skip generation. Failure cleanup only updates a matching drawing marker. Recovery from an interrupted stream excludes standalone Chroma captions. On narrow screens the motion panel leaves room for the Chroma launcher.

The optional `requestId` in `extra.handyPicture` is random and scoped to one draw. No new external endpoints or shared secrets are required. To roll back, reinstall the Handy archive from `1675a85` and reload. No Chroma data migration is necessary.

Run `npm test` with an optional trusted Chroma checkout to exercise both clients and the actual worker selector against local fixtures.

```sh
export CHROMA_CLIENT_DIR="$PWD/../chroma-likeness/extension/Chroma Likeness"
export CHROMA_SERVER_DIR="$PWD/../chroma-likeness/server"
npm test
python3 scripts/package-release.py --check
```
