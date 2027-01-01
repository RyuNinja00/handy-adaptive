# Train a motion library

## Hybrid trainer on Windows

**[Download the trainer ZIP](dist/handy-adaptive-trainer.zip)** and choose **Extract All**. Keep the folder somewhere writable. You can keep your existing Marinara extension. No device connection is needed for training.

1. **Start LM Studio.** Load a vision model and start its server under **Developer** on port **1234**.
2. **Double-click Start Trainer.bat** in the extracted folder. Leave the launcher window open. The trainer opens in your browser. If the page does not open, paste the private address from the window into your browser.
3. **Click Browse** and choose a small folder with matching files like scene.mp4 and scene.funscript. The trainer also searches subfolders. If several models appear, choose your vision model.
4. **Click Install & train.** On later runs the button says **Start training**. Leave the defaults for a first trial. The three-second interval helps with short changes. The classifier runs on the CPU to leave GPU memory for LM Studio.
5. **Review labels** opens a new tab. Watch a few intervals, check correct labels, fix errors and click **Save**. Return to the trainer tab and click **Build library**. Use **Show in folder** to find the result.
6. In Marinara, open **Handy Adaptive** settings, click **Import motion_library.json** and select that file. Choose **Exit** in the trainer when finished.

### Personal classifier

**Updating an existing Windows trainer.** Save your edits and exit. Back up the installation. Extract the 0.28.0 trainer ZIP and copy the contents of its Handy Trainer folder into your existing one. Keep `handy_cache` (including `visual.sqlite3`) and `.hybrid`. Alternatively extract separately, copy the cache and install the classifier via **Advanced options → Install / repair** if needed. Confirm the version beside Exit. No extension update is required.

**Sequence recovery in 0.28**

1. In step 4 select **Sequence recovery · offline · 0.28** and click **Preview changes**. Leave richer features off for a first pass. Saved rich features are reused. Manual labels and previously accepted predictions stay in place.
2. Read the comparison for previously unknown checks. It shows correct recoveries, errors and abstentions before final vetoes. The global model excludes the test recording. The local comparison can retrieve distant manual checks in that recording. Results on reviewed material can differ from unreviewed intervals. The older fixed comparison measures proposals before recovery.
3. Expand **Selected intervals** to spot-check the new labels. In Review labels choose **Retained recoveries · 0.28** to isolate sampled changes. The retention count tells you how many selected windows contributed actual phrases to the capped library. Save any corrected rows in Review labels, then preview again. Background suggestions alone never update an export.
4. Optionally connect the original videos and choose your vision model in step 2. **Sequence recovery + verify in LM Studio · 0.28** runs the offline pass too. Matching completed 0.27 reads are reused. A missing or malformed response gets one additional blind attempt on four shifted frames. A valid disagreement is final for that read. Results are cached in `verification-028`. Verification spot checks are separate from the offline comparison.
5. **Save 0.28 library** writes `motion_library.personal-028.json` beside the launcher. Import this file into Handy Adaptive. The preceding 0.28 file gets a `.previous` backup. To roll back, import your older library or select the original mode. Keep your cache and installed weights in place.

**Optional regression data.** Exit the trainer and run `Export test data.bat`. The local `Trainer-test-data.zip` includes pseudonymous labels for custom acts, built-in labels, motion, timing, classifier evidence and derived image features. Treat it as private. It excludes video files, original names, notes, keys and profiles. No upload occurs. It is a test fixture only. For a local comparison without exporting, run `.hybrid\venv\Scripts\python.exe trainer\regression28.py --test handy_cache` from the trainer folder.

**Recover unknowns in 0.27**

1. Save and close review tabs. In step 4 choose **Recover unknowns · offline**, then **Preview changes**. Start with richer features off. Enable them with your videos connected if checks lack features. No new weights or initial training run are required.
2. Compare the two offline rules on the same previously unknown checks. Watch wrong recoveries and coverage together. Expand **Selected intervals** to inspect a decision. These counts precede motif selection. The original review rows stay unknown unless you explicitly check them.
3. Optional for remaining candidates — select your local vision model in step 2, keep videos accessible and choose **Recover unknowns + verify in LM Studio**. **Preview + verify** includes the offline pass. This sends new frame samples only to the configured local LM Studio service and may take time. Stop and resume with the same settings. Successful reads, including disagreements, are cached in handy_cache/verification-027. For each qualifying category it also tries up to 12 earlier manual checks using predictions from models trained on other recordings. One false confirmation blocks that category for this verification pass. Spot checks can be sparse or unavailable and are separate from the independent offline audit.
4. **Save 0.27 library** publishes the staged preview as `motion_library.personal-027.json`. A prior 0.27 export is backed up with suffix `.previous`. Import the file in Marinara. To roll back, import your earlier library. New manual checks require another preview. The diagnostic logs are `handy_cache/personal-027.json` and `handy_cache/personal-review-027.json`. Keep your cache private.

**Earlier preview modes in 0.26**

1. Open the updated trainer from the existing folder. Confirm the old checks appear. Save and close open review tabs. You can keep Qwen unloaded. Start with richer features unchecked. Previously stored features are reused automatically.
2. In step 4 run **Preview changes**. Strict mode checks direct evidence. Corroborated mode also tests incomplete views against independently checked examples. Choose a mode and preview again to compare. Only the latest preview can be saved.
3. Inspect fixed proposal counts, independent audit errors, confusions and reasons per category. The first eligible preview locks a local set of checks. Edits to this set disable the fixed comparison. If needed, exit, rename `handy_cache/benchmark-026.json` and preview to start a different baseline. Keep the original for comparison.
4. Open selected intervals by timestamp or filter Review labels by personal corrections. The preview lists decisions before motif sampling. Standard quality, rating and library size limits still apply. Background refresh updates suggestions only. Changed labels require a fresh preview. No verified changes can still be a valid result.
5. Choose **Save 0.26 library** to write `motion_library.personal-026.json`. The previous 0.26 export is kept with a .previous suffix. The other builds and original analyses stay in place. Import the new file to use it. To roll back, reimport an older export.
6. For a device switch on an installed CUDA build choose the desired classifier and click **Use device**. A failed test keeps the previous selection. A CPU-only PyTorch installation needs **Install / repair** once to add CUDA. Keep the same device and settings on a partial video to maximize prediction reuse.

**Original 0.25 comparison workflow**

1. Choose **Check folder** with your existing media folder. Leave Recheck off. In step 4 click **Build personal library** with richer features unchecked. No LM Studio call, video rescan or initial Fill missing examples step is necessary. This uses the whole saved cache, including partial analyses. The folder locates media for playback and the optional richer pass.
2. Read **Last personal library build** and **Results by category**. Compare fixes, incorrect changes, and remaining unknowns. The classifier can offer review suggestions even if no category qualifies for automatic changes. The earlier visual memory score measures a different model and uses a smaller sample.
3. Open **Suggested checks** or **Review labels → Show → Personal suggestions**. Check the video before accepting. The reason badge tells you why a proposal stayed in review. Use **Save**. With background refresh enabled at build time, the trainer refits from cache after saves. Choose **Refresh suggestions** when ready. A background update never rewrites your library. The personal export filter refers to a completed build and is cleared when checks change. Rebuild to see new exported corrections.
4. To inspect a retry click **Review recovered intervals** after it finishes. For a previous retry choose **Show → Recovered on retry**. This finds still-unchecked recoveries, including earlier versions. **Latest retry** is available for batches tagged by 0.25. Older data cannot distinguish runs. J and K jump between matching intervals. **Play matching rows only** skips gaps during playback. The low confidence filter shows known model labels below 75%. **Unknown only** covers remaining unknowns. Filtered views disable Check all. Saved manual checks outside the filter stay intact.
5. If coverage is weak, enable **Read richer frame features from original videos** and build again. This may take considerable CPU and network time. Four frames per relevant interval are processed locally. Stop and repeat with the same option to continue from cached features. Keep the share connected. A missing or ambiguous source leaves existing saved evidence available. Dense features are automatically reused on later builds.
6. Click **Build personal library** again after checking labels, then **Show in folder** and import `motion_library.personal.json`. The previous personal export is backed up as `motion_library.personal.json.previous`. Standard, consensus, refined and adaptive outputs remain separate. Reimport your earlier library for rollback.

**What it learns.** A regularized linear classifier fits local weights from the current checked labels. It combines visual features, frame-classifier scores, contact and pose observations, motion measurements and neighboring observations across contiguous intervals. It never changes LM Studio, the base weights or manual labels. Missing frame descriptors limit the evidence-only path to suggestions. A single video can supply similar examples for review. Automatic changes require out-of-video evaluation or a separately verified gap between manual checks. Deep and position labels retain the existing focused-evidence checks. Precision estimates are sample-dependent. The classifier can still miss cases or propose wrong labels.

**Privacy.** The new table in `handy_cache/visual.sqlite3` contains derived visual features. The private decision log `personal.json` and review cache `personal-review.json` in that folder can identify videos. Keep them local. Only import the motion library. The personal build does not call an AI provider. The trainer's normal model list check and explicit analysis or retry operations still use the configured local server.

### Adaptive matching

In step 4 select **Adaptive matching** and click **Build adaptive library**. This is optional and starts off. It uses saved labels across the full cache, including partial analyses, and includes saved consensus. The local classifier can read missing features from accessible videos. LM Studio is unnecessary. Import **motion_library.adaptive.json** to try the result. Reimport any previous library to roll back. Your normal, consensus and refined exports stay in place. Uncheck Adaptive matching for the previous refinement method.

**What to check next.** Read the source counts and open **Suggested checks**. Each link opens the review page at a selected interval. Watch before checking or correcting it. Save, then close that review tab before opening another one. Repeat the adaptive build to update the list. Up to 12 suggestions span different videos, with up to three per file and visual and time spacing within each file. Conflicting answers and unresolved intervals take priority. Also include some ordinary examples when teaching to avoid a sample dominated by difficult cases.

**Matching across videos.** The closest checked example in each independent source votes separately. Matching requires two sources within 22% bit distance and a gap of at least 6 percentage points between the second match and the nearest competing label. The trainer tries stricter margins if needed. At least 20 time blocks across three sources must meet 95% precision overall and 90% within each contributing source. A block counts as incorrect if any accepted prediction for that label in it is incorrect. Replacing a known answer also requires five successful corrections from that specific old label to the proposed one across two or more sources, with no observed losses for that pair at the selected margin. The trainer groups duplicate scripts and known media identities. It can still miss duplicates with different identifiers.

**Short gaps.** For an isolated unresolved interval of 2 to 3.1 seconds, adaptive matching can use two immediately adjacent manual labels. They must agree, both visual signatures must be close, and the saved contacts and specialist votes must support the result. Additional checks apply to disputed subtypes. This path can work even with a single reviewed video. Automatic answers cannot extend a chain.

**Evidence checks.** Personal and adaptive changes must pass the same verification at export. A visual match cannot replace a failed independent chest-contact check. Oral depth needs a compatible focused read. A deep classification also requires repeated low points or a sustained low hold and specialist support. Position labels need matching focused posture evidence. If a rule fails, the original prediction or unknown remains available for review. Checked labels always take priority. Reason counts appear in Last refinement and individual blocked proposals stay in the local report.

**Understanding the report.** For four or more checked source groups, a second evaluation fits visual rules and thresholds without any of the test videos. It compares eligible saved predictions with the adaptive visual rules on the same checked examples, including usable unknowns. Outdated or unavailable original answers cannot be scored. This is a diagnostic for the visual rules only. It does not measure the complete export, temporal gap filling or your future accuracy. The per-label report shows precision (correct among predictions) and recall (correct among checked examples of that label). A dash means there is no denominator. Both calibration and testing use bounded samples. The local file `handy_cache/adaptive.json` records decisions, evidence and suggested checks. Keep it private.

### Refine from saved labels

1. Save your checks in **Review labels**. For short sessions use **Quick review** to pick up to 12 spaced rows per video, including disagreements, unfamiliar views and ordinary examples. Similar cached views are grouped. Check correct predictions too. Use several unrelated videos per label.
2. In step 4 choose **Refine from saved labels**. This includes the work of filling missing examples for refinement and applying saved consensus evidence. No need to run the other buttons first. It uses every saved analysis, including partial ones. Keep original videos available for missing features. The installed classifier runs locally without LM Studio and keeps derived features for next time.
3. Read **Last refinement**. A qualified label can fill unknowns. Revising existing answers takes extra evidence. If no labels qualify, the export still uses your checks and saved consensus. Try the same labels in different videos where possible. Check the private decision history for this run in `handy_cache/refinement.json`.
4. Import **motion_library.refined.json** in Handy Adaptive. Repeat step 2 after another batch of checks or new videos. The personal rules are rebuilt from your current labels each time. Removing a check removes that vote on the next run. For rollback, reimport your standard or consensus library. The previous refined build is kept as `motion_library.refined.json.previous`. Copy it to a new .json file to import it.

**How the rules are learned.** Each pass uses up to 96 checked intervals per label per video. Videos linked by media, path or script share a group. No automatic correction can use its own group as a visual example. A strong match needs nearby examples from two other groups. The trainer calibrates label margins on held-out groups, using at most one vote per predicted label per 12-second block, at least 20 blocks from three groups, and at least 95% observed precision. To replace a prediction it also needs at least five winning disagreements across two groups and no losses among comparable disagreements at that margin. Earlier predictions with obsolete timing cannot count as wins. The report describes your calibration sample. It cannot guarantee future accuracy. No automatic result becomes a checked example.

**Other controls.** Fill missing examples updates the smaller review suggestion model. Compare models on checked labels runs fresh LM Studio inference for the original hybrid and optional consensus pipelines. If a video moved under the chosen folder, the benchmark can locate a unique nested file with the original filename and matching script. Retry and saved contact tools update individual analyses. Refinement leaves analyses intact. The regular and consensus export buttons keep their existing behavior.

### Automatic consensus without review

This option starts off. To try existing training, enable **Automatic consensus for unresolved intervals** and click **Build consensus library**. This works offline with saved hybrid evidence. It uses the whole installation cache, including usable parts of unfinished analyses. The build leaves your analyses and normal library alone. Import **motion_library.consensus.json** using the usual import button. Reimport your original **motion_library.json** to switch back.

For new pairs, enable the option before **Start training**. To revisit completed pairs, also select **Recheck finished pairs in this folder and keep manual labels**. After training, build the consensus library. The trainer may ask your existing vision server to inspect four different frames on selected conflicts. This can take longer. It saves the extra evidence in the analysis cache. It never turns a prediction into a manual example.

When the evidence agrees on the activity but depth or posture is uncertain, the export can use a broader label. It leaves unsupported cases unresolved. A broad label will still count as a miss for an exact subtype in the benchmark.

With checked labels and the original media available, use **Compare models on checked labels** with consensus enabled. Both modes share the same fresh initial prediction. The report separates exact matches, broad matches, coverage, precision on new predictions and results by source. Scores describe this sample only. Extra exported time alone cannot establish accuracy.

For the command line, use `python trainer/trainer.py build handy_cache --consensus`. For an online run add `--hybrid --frames 4 --consensus` to analyze, auto or benchmark. An explicit custom output path controls where the file goes.

### Personal visual learning

**Review labels → Best to teach first** puts disagreements, unfamiliar frames and uncertain results near the top. It spreads the first choices across the video. Watch a row, correct its label or check the existing one, then **Save**. A **Use** button applies a suggestion and checks that row. Review it before saving. Only use **Check all** after verifying every known label.

The Windows trainer fits a personal classifier on Save and reloads it at launch. You can change or uncheck a label and save again. This updates the examples without modifying Qwen or the downloaded DINOv3 weights. Suggestions can draw on the same video during review. They never replace accepted results on their own. To update Marinara, build and import your motion library as before.

**Upgrading** — Exit the trainer. Copy the contents of the new Handy Trainer folder into the existing installation beside Start Trainer.bat. Keep both `.hybrid` and `handy_cache`. Open the trainer and look under **Saved examples**. If **Fill missing examples** appears, click it with the original videos accessible. This reads two frames per selected example locally without requiring LM Studio. Missing features are also collected at the beginning of a new analysis or unknown retry. Interrupting a pass preserves completed features. Reconnect a missing share and try again.

**What is learned** — The frozen classifier pools each interval's normalized features into a 2,048-bit signature. A binary linear classifier learns one set of weights per checked label from feature majorities. Its score is combined with the closest example. The trainer samples up to 24 checked intervals per label per video, or 8 for older analyses. Unknown, idle and unresolved depth are excluded. Nearest-example search uses up to 256 examples per label. The feature database `handy_cache/visual.sqlite3` stays local and contains derived visual information. Treat it as private. To clear it, exit and delete that file. Saved labels can recreate features from accessible videos. No images or personal classifier weights are included in the motion library.

**Accuracy on held-out videos** groups all examples of a source together using the script fingerprint and known media identity. Up to 12 folds with up to 96 test intervals each bound the work on Save. Folds without two training classes are skipped. Missing suggestions count as misses. The paired comparison uses the same checked intervals for both original predictions and the personal classifier. Corrections often favor hard cases and nearby intervals can be similar. This is a diagnostic for your examples. To measure performance on typical material, check correct examples too and include several unrelated videos per label.

**Optional speed setting** — Leave **Skip LM Studio on validated visual matches** off at first. Only handjob and footjob can qualify. Each requires at least 30 strong held-out predictions across at least three sources with at least 97% precision. These are conservative starting rules, not guarantees. At runtime the personal classifier must have strong support from other sources and every specialist vote must agree, with a median specialist score of at least 0.90. Other cases still use LM Studio, including all retries. When routing is active, the classifier runs first, so rare matches may make a run slower. Changing the setting or updating a qualified model can invalidate cached predictions on a partial run. The original benchmark under Advanced options still compares the primary and hybrid decisions separately.

### Speed and progress

The bar measures the **current video**. The queue counter changes when a file finishes. The timestamp is the point reached in the script. Each section ends at an interval boundary or a manual label boundary. After three completed intervals the estimate uses elapsed time across the last 20 intervals, including cached and idle ones. Second checks count extra passes, even when a frame read fails. Changing scene complexity and cache hit rates can still affect the estimate. The step timer shows how long the current operation has taken. A long wait alone cannot tell you whether a model has stalled.

- **Default** keeps four primary samples and the usual verification rules. FFmpeg reads nearby samples together, with independent seeks as a fallback. On CPU the classifier runs alongside the local vision request. CUDA keeps them sequential to avoid sharing GPU memory under load.
- **Advanced options → Fast classifier** skips evaluating horizontal mirror copies. It preserves original frames, script timing and verification checks but may change scores. Compare results with **Compare models on checked labels** before relying on it for difficult scenes.
- **Analysis interval** of five seconds reduces the number of model requests for long scenes. Keep three seconds if short changes matter.
- **Resuming** works best with the same mode, interval, device, model and source files. The default accepts matching predictions from v0.19.2. Changing Fast classifier gives new predictions a different cache key. Finished files stay skipped unless you select Recheck. Stop and wait for confirmation before replacing trainer files.

### Review broad suggestions

Open **Review labels → Broad & context suggestions** for a selected video. This reads saved evidence locally. Watch each interval before choosing **Use**. A suggestion becomes a checked label only when you accept it, and **Save** applies it to the library inputs. You can leave a row unknown or select a more precise label. The filter hides rows as you accept them.

A context suggestion uses two matching adjacent checks or strong original predictions around a single gap up to four seconds long. Visible contact and the local classifier must agree. Where depth or posture is unresolved, the suggestion stays broad. No suggestion can become another suggestion’s evidence. A conflicting personal match is marked for inspection and can be manually confirmed.

- If both models support oral contact and the script cannot confirm depth, the trainer can suggest **oral_unspecified**. It also flags tentative mixed-contact cases when at least three of four frames support oral involvement. These need particular care because hand movement may dominate.
- If all four contact observations and the specialist agree on the broad activity but the position readings conflict, the trainer can suggest **intercourse**. It never uses that conflict to choose a position.
- Review saves keep the original interval boundaries except where you split or edit part of an interval. Earlier versions could shift boundaries on save. A warning indicates stale predictions. The trainer excludes them from broad suggestions and paired visual scores. It keeps manual labels. **Retry unknowns in LM Studio** can collect fresh evidence for unresolved rows while the original video is accessible. Old boundaries cannot be reconstructed reliably from the shifted cache alone.

### Optional · retry one video in a saved video

Save edits and close the review tab. In **Review and refine → Optional · retry one video**, choose the saved video.

1. **Use saved contact evidence** uses only the original analysis. The count shows how many intervals qualify. A disabled button means none qualify. The new **oral_unspecified** label keeps mixed or hidden depth separate from both **blowjob** and **deepthroat** in the library. This needs clear primary contact evidence. Contradictory contact, a different activity in focused frames, malformed replies and changes without evidence of mixed depth stay unresolved.
2. **Retry unknowns in LM Studio** uses new sample times and a shorter prompt with the selected LM Studio model. It keeps the original interval boundaries. Only unresolved automatic predictions are eligible. No neighboring labels are copied. An unchanged valid retry is skipped on subsequent attempts. Failed reads and malformed replies can be retried. Stop and resume using the same button.
3. Reopen **Review labels**. Expand **Why?** for a count by reason or use **Unknown only**. The “unsure” total also includes low-confidence labels. Rows can group adjacent intervals. Check a few recovered labels and correct them before building.

In 0.24.0, a retry may establish `oral_unspecified` when both four-frame reads have unanimous, high-scoring specialist support, at least three oral contact observations each, and no conflicting contact in the retry. This path never selects a specific depth. The revised retry key lets previously attempted unknowns run once more. Optional online consensus can also check a two-and-two contact split with four shifted frames. The split alone cannot add a label.

The first recovery or retry preserves the original analysis as `handy_cache/<name>.analysis.json.before-retry`. The backup stays local. It is excluded from library builds. A new retry may still take time when many intervals are unknown.

### Network folders

Select the folder **before** opening Review labels, filling missing examples or refining. The trainer checks moved pairs by the video filename and script fingerprint. Choose a narrower folder for duplicate matches. Keep a matching script beside the video, or a unique matching script elsewhere in the selected tree. A moved legacy analysis with a visual ID also requires the original file size and modification time. A copy that changed its timestamp needs the original or a new analysis in a separate cache. New analyses and actual retries store a path-independent sample of the file. This is a fast identity check, not a full-file comparison.

Keep the trainer on your PC. Select the network folder with **Browse**, or paste the full path, such as `\\server\share`, `//server/share` or `Z:\Videos`. A share root is supported. **Check folder** tests whether Windows can list the folder, even with LM Studio off. It does not open media or modify the share. Training also searches subfolders, so choose a smaller subfolder if you only want to analyze a few files.

If the check fails, open the same path in File Explorer and sign in there. Run the trainer as the same Windows user. If a mapped drive is unavailable, paste the server and share name directly. Keep the share connected while training or reviewing.

### First run and troubleshooting

- **Python missing** — Accept the offer to install Python 3.12 with WinGet, or install [64-bit Python 3.12](https://www.python.org/downloads/windows/) with pip and Tcl/Tk. Versions 3.10 through 3.13 are supported. Reopen Start Trainer after a manual install.
- **No model** — Check that your LM Studio server is running on port 1234. Click **Retry**. If authentication is on, enter the key and retry. The page checks a test image before analyzing your videos.
- **Installation** — Allow internet access and several GB of free space. Setup installs Python dependencies and FFmpeg in .hybrid and verifies about 1.22 GB of model weights. **Advanced options → Install / repair** reinstalls packages. Use **Use device** for a runtime switch within a compatible environment. CUDA requires a compatible NVIDIA driver and enough free VRAM for both models.
- **Stop or resume** — Click **Stop & save** and wait for confirmation. Start again with the same folder, model, interval and Recheck setting. Saved work is reused. Keep the launcher open while training or reviewing.
- **No usable labels** — Check the matched filenames and look at handy_cache/unpaired.txt if skips are reported. In review, save corrections for intervals with usable movement. Rebuild after editing. Review and build work with LM Studio off.
- **Privacy** — The page connects to LM Studio at 127.0.0.1 on port 1234. Use a local vision model. The launcher remembers your folder, model and interval locally. It does not write your key to preferences. The cache and library can contain paths, labels and model notes. Keep them private.

### Previous training and accuracy checks

Back up the old installation. To reuse past labels, copy **handy_cache** beside Start Trainer before opening it. Leave the old Python environment behind. Tick **Recheck** to revisit completed pairs in the selected folder and keep manual labels. Check any existing .labels.csv files first because they count as manual input. Build uses the entire cache, including partial work. For an isolated trial, use an empty cache and a small folder with no label CSVs.

After checking both correct and incorrect examples, choose **Advanced options → Compare models on checked labels**. The comparison uses the same windows before and after hybrid checks. Reports in .hybrid/comparison-*.json omit frames, paths and notes. The benchmark leaves training unchanged.

The full repository also contains **Hybrid.bat** for the original console menu and **Train.bat** for the single-model workflow. You can skip the console instructions below when using Start Trainer.

### What the two models decide

The [JAV act classifier](https://huggingface.co/gooner-dan/jav-act-classifier) uses the [DINOv3 image encoder](https://huggingface.co/timm/vit_large_patch16_dinov3.lvd1689m). Review the linked model cards and [DINOv3 license](https://huggingface.co/timm/vit_large_patch16_dinov3.lvd1689m/blob/main/LICENSE.md) before installing. Weights are fetched from pinned revisions during setup and excluded from the ZIP. The small adapter is loaded with weights-only deserialization. The backbone uses safetensors. The implementation uses a center crop, horizontal flip averaging, class and mean patch features and independent sigmoid scores.

The general vision model receives the original four frames and script context independently. For a broad specialist vote, a class needs a frame score of at least 0.70 and a margin of 0.15 over the next class, followed by a strict majority of frames. The group tag is ignored. A strong conflicting prediction sends recognized labels to review. A custom label outside this mapping keeps the standard trainer's checks. The existing chest-contact check additionally requires specialist support in hybrid mode.

| Decision | Required evidence |
|---|---|
| blowjob vs deepthroat | The frame classifier only recognizes the broader oral class. The trainer separately samples script lows for **both** initial labels. At least two clear near-base observations, no contrary partial observation, two initial oral scores of at least 0.50, and recurring or sustained low motion are needed for deepthroat. A single isolated low or obscured depth cannot establish it. |
| cowgirl vs reverse_cowgirl | A second visual request checks whether the upper partner is astride and oriented toward the other person's head or feet. It omits the original label, classifier scores and motion hints. |
| doggy vs riding or prone | The second request distinguishes a supported rear-entry posture from lying face down and from being astride. A rear camera angle alone is insufficient. |
| Unclear position | Clear intercourse with obscured posture may use the generic intercourse label. Conflicting specific postures go to review. |

The normalized script convention is 0 at the base and 100 at the tip. Starting thresholds are a low position of 20 or below, a return to at least 35 before counting another low, or at least 650 ms continuously low between sampled points. These are heuristics. They can miss short events, compressed scripts and poorly synced videos. A depth label describes visible evidence, not internal anatomy. Script motion alone cannot promote an oral label. Review or split uncertain windows. Manual decisions take priority.

**Reading your comparison.** The top-level scores are hybrid results. The first_pass section is the same run before specialist and subtype checks. Inspect false positives, recall and coverage together. Include both oral classes and both riding orientations across multiple videos, with easy and difficult negatives. The benchmark samples up to ten windows per label by default and omits personal motion hints. A high precision score with low recall may simply reflect too many abstentions. Model scores and the 0.75 confidence cap on changed labels are heuristics. They are not measured accuracy.

**Advanced use** from the extracted folder after setup

```powershell
.hybrid\venv\Scripts\python.exe trainer\trainer.py guided --hybrid --recheck
.hybrid\venv\Scripts\python.exe trainer\trainer.py benchmark --hybrid --per-label 25 --report comparison.json
```

The same --hybrid and --device cpu or cuda options work with analyze and auto. For a repository checkout, tests/hybrid_local_smoke.py checks the installed classifier on synthetic frames. The ordinary test suite uses fixture scores and requires no model download.

## Testing label accuracy on Windows

The following steps use the optional single-model console launchers in the full package.

1. Unpack the update into a new folder. Keep your original folder, cache and motion library as a backup. No extension reinstall is needed for these trainer changes.
2. For a clean trial, put a few matching video and script pairs in a test folder without label CSVs. Start LM Studio locally, run **Train.bat**, choose that test folder and select **Detailed** (5 seconds, four 640-pixel-wide frames). A saved detail choice takes precedence over the new default. Use 3 seconds when cuts are frequent. The command line still defaults to 10 seconds.
3. In **Review**, watch a mix of ordinary clips, known errors, actual positive examples and difficult lookalikes. Check correct rows as well as correcting mistakes. Save only rows you verified. Don't use “check all” to create test data. Use **other** for a clear non-match. Leave ambiguous rows unchecked. Skip building until you are satisfied.
4. Run **Benchmark.bat** with LM Studio running on localhost port 1234. Choose a vision model and record the results. Load another model, run again and compare the same sample ID. This uses the saved checked windows with accessible videos, up to 10 per label, including manual CSV labels. It asks again with no saved answers or personal motion hints. The act menu is shared. It leaves your training cache and library alone. The model sees the images and motion description. It never gets the correct answer or your review notes.
5. For a larger test, run the following from the extracted **handy-adaptive** folder. Pick a different output name each time.

```powershell
py trainer/trainer.py benchmark --per-label 25 --report model-A.json
```

**Reading the results.** Precision measures how often a predicted label was right. Recall measures how many true examples it found. Coverage measures how often it made a decision. Unknowns count as misses in accuracy and recall. A model that never predicts a difficult class has undefined precision (null), and zero recall if there were real examples. Confusions show the correct label followed by the prediction. Check failed reads and malformed replies before comparing models. Scores count windows, so adjacent windows are correlated. Balance the sample across videos and reserve whole videos for the final comparison. A handful of hand-picked mistakes is useful for debugging but cannot estimate typical performance.

### Rechecking previous work

For a trial on previous work, copy the old **handy_cache** folder into the new installation before running **Recheck.bat**. For a small trial select a subfolder of paired files. The library build uses the entire current cache, even when you only recheck a subfolder. To isolate a trial, start with an empty cache. Use the same launcher to resume after a stop. **Train.bat** still skips completed pairs.

Recheck reads the newest labels CSV, preserves manual labels, fills gaps, retries malformed replies and refreshes stale model answers. If the CSV is missing it uses saved manual windows. A CSV copied wholesale from an old review sheet counts as manual input, including any wrong guesses. Correct it before rechecking. Matching cached predictions are reused when the model ID, endpoint, time bounds, frame settings, video size and modification time, definitions, hints and classifier revision agree. If you swap weights under an unchanged model ID, use a fresh cache or a different model ID.

The CLI equivalent is `py trainer/trainer.py auto "D:\TestPairs" --recheck --window 5 --vlm-url http://localhost:1234/v1 --model YOUR_MODEL_ID --no-build`. Use the guided review page or run `py trainer/trainer.py review`. After review, build and import **motion_library.json** into Handy Adaptive in Marinara.

### How evidence affects labels

The model reports the active contact per frame and whether the action changed. For an act, a strict majority of sampled frames must support one contact with at least two votes. A different visible contact or a reported change sends the window to **unknown**. **titjob** also requires a model confidence of at least 0.80 and agreement on a second set of offset frames. The second request uses the same model and omits the initial answer and script. These are conservative heuristics. Confidence is self-reported, and the model can repeat a mistake. Review badges explain rejected candidates. A build skips unknowns and unverified legacy automatic **titjob** labels. Manual labels take priority.

The new labels are **oral_manual**, **spooning**, **prone**, **seated** and **intercourse**. The last is a fallback for clear intercourse when posture is uncertain. The library includes only labels with usable motion. The trainer builds motion statistics and phrases. It does not fine-tune model weights.

**Privacy.** Benchmark.bat targets local LM Studio. The other launchers discover servers, including VLM_URL if set. Check the displayed endpoint before proceeding. Remote servers receive sampled JPEG frames, definitions and motion context. Cache files and review CSVs may contain local paths, labels and descriptions. Keep those private. Only use material you are authorized to process.

## How the pieces fit

```
your video + .funscript ──► trainer.py analyze ──► review CSV (you fix labels)
                                 │  (vision model watches the frames and
                                 │   relates the performers' movement to
                                 │   the stroke pattern)
                                 ▼
                         trainer.py build ──► motion_library.json ──► import in SillyTavern
                                                                         │
 AI writes <handy act="blowjob" intensity="0.6"/>  ──►  synthesizer ─────┘
                                                        improvises new motion from the
                                                        library + your learned taste
```

What gets learned per act:
- **Statistics**: stroke rate, stroke length, where in the range it happens (tip vs base), how irregular the rhythm is, up/down asymmetry, how often it pauses.
- **Motifs**: dozens of short 3–8 s stroke phrases cut from your scripts. During play they're re-timed, re-scaled and jittered, and mixed with phrases generated from the statistics, so motion resembles the examples without repeating them.
- **Descriptions**: the vision model's notes on how the bodies move and what each kind of stroke corresponds to. These go into the AI's prompt so it understands the act's character.

Then **your feedback** layers on top, per act. If you keep pressing *Slower* and *Tip* during blowjobs, that act shifts permanently for you. ❤ and 👎 also rate the specific motifs that were playing, so liked phrases come up more often.

## 1. Install the tools (once)

- **Python 3.9+** and **ffmpeg**. Check both with `python3 --version` and `ffmpeg -version`.
- **A local vision model** behind an OpenAI-compatible API. The easiest route is [Ollama](https://ollama.com):
  ```
  ollama pull <your gemma 4 vision tag>     # check the exact name on ollama.com
  ollama list                                # note the model name
  ```
  LM Studio, llama.cpp `llama-server`, KoboldCpp and vLLM all work too. Just pass their URL with `--vlm-url`.

> **If the model refuses or gives vague labels** (some instruction-tuned models avoid explicit imagery): try a less filtered community variant, or skip the vision step entirely and label by hand (step 3). Your manual labels always win over the model's, and the motion learning itself only needs the labels plus the script.

## 2. Prepare example pairs

Put each video next to its script with the **same name**:
```
training/
  scene01.mp4      scene01.funscript
  scene02.mkv      scene02.funscript
```
Tips for good examples:
- Use **well-synced, hand-made** scripts. Auto-generated or offset scripts teach the wrong thing.
- Aim for **2–5 minutes of footage per act**, spread across **several different videos and scripters**. Variety beats volume.
- Clips can contain several acts. The trainer splits them up.
- Only use legal content of consenting adults.

## 3. Analyze

Guided mode (`Train.bat`, `train.command`, or `python trainer.py` with no options) asks for **one folder** and searches every sub-folder of it. A script may sit in a different folder from its video (same name, in a matching folder, or the only one with that name). Videos it can't pair are left out and listed in `handy_cache/unpaired.txt`. The `analyze` command below works on one folder at a time.

```
cd trainer
python3 trainer.py analyze ../training --model <model name>
```
For each 10 s window the trainer:
1. measures how the script moves (speed, length, depth, rhythm, pauses),
2. grabs 4 frames from the video,
3. tells the vision model what the stroker is doing in that window and asks it to identify the act, describe how the performers move and **explain how that motion maps onto the strokes** (for example: "deep strokes are her taking him fully, the short flicks are her tongue at the tip").

Output goes to `handy_cache/`. That folder holds `<video>.analysis.json` (the full data) and `<video>.review.csv`, which you'll check next.

Useful options:
| option | what it does |
|---|---|
| `--window 6` | finer segmentation (default 10 s) |
| `--frames 6` | more frames per window (slower, often more accurate) |
| `--labels "blowjob,handjob,riding,..."` | your own act vocabulary |
| `--vlm-url http://localhost:1234/v1` | LM Studio / other servers |

Vision results are cached. See the recheck instructions above for refreshing earlier predictions.

## 4. Review and correct (important)

Open `handy_cache/<video>.review.csv` in any spreadsheet app. Each row is a segment with the model's guess, confidence, notes and a plain-language description of the script's motion.

- Fix any wrong `act` values. You can invent new act names too, such as `slow_sensual_bj` or `edging`. Anything you name becomes an act the AI can use.
- Adjust `start` / `end` times if a boundary is off (`m:ss` or seconds).
- Edit or add `notes`. They end up in the AI's prompt, so a line like "teasing licks with long pauses, then sudden deep strokes" is very useful.
- Set a row's act to `other` to exclude it.

Save it **next to the video** as `<video>.labels.csv` (e.g. `training/scene01.labels.csv`), then run `analyze` again. It will use your labels and keep the cached vision notes.

You can also skip the vision model completely: write `scene01.labels.csv` by hand (`start,end,act,notes`) and run `analyze --vlm-url ""`.

## 5. Build the library

```
python3 trainer.py build --out motion_library.json
```
It prints a table per act showing how much time it saw, how many videos, how many motifs and a motion summary. Sanity-check the summaries. If "blowjob" says *very fast, full-length*, a label is probably wrong.

Optional: `--summary-url http://localhost:11434/v1 --summary-model <text model>` has an LLM condense all the notes for each act into one clean description.

## 6. Load it in SillyTavern

Extensions → **Handy Adaptive** → **Import motion_library.json**. The control panel's act menu now lists your acts, and the AI's prompt includes their descriptions.

**Test each act by hand first.** Pick it in the panel, press ▶, move the intensity slider and steer with the buttons. That's also your first round of taste training.

## 7. Keep teaching it

There's no fixed script for any act. When the scene turns into a blowjob, the engine builds the motion from phrases it learned from your examples, adjusted to your settings for that act. Over time it learns three things:

1. **Settings per act**: speed, stroke length, tip vs. base, and how organic vs. mechanical. The adjust buttons change these immediately, and part of each change is kept for next time.
2. **Which phrases you like**: every learned phrase keeps a running average of how you reacted while it played. ❤ counts +1, 👎 counts −1, and finishing with no reaction counts as a weak "fine".
3. **Which phrases you like together**: the same averaging is applied to phrase *pairs* (phrase A followed by phrase B). That's how it learns, for example, that a teasing tip phrase followed by a slow deep phrase works for you.

**At first it explores**, sampling widely from the library. **As your ratings for an act build up, it settles**, mostly chaining the phrases and combinations you've liked, with less randomness in the timing and depth. It still tries something less proven about 1 phrase in 15, which is how new favorites and combinations get found. It also avoids grinding one phrase over and over, unless you've rated it repeating itself.

The settings show each act's status: *still exploring* → *learning your taste* → *dialed in*. **Try new things** sets the balance: low sticks to proven favorites, high experiments more.

In a simulated test with a user who mostly said nothing and only occasionally rated, about 95% of the phrases played were ones that user liked after roughly 5 minutes. Within about 20 minutes, the engine had also picked up which specific combination they preferred.

| you do | it learns |
|---|---|
| Faster / Slower / Longer / Shorter / Tip / Base / Wilder / Smoother | changes the motion immediately, and part of the change is kept for this act |
| ❤ Love this | the current settings are pulled strongly into this act; phrases and phrase pairs from the last ~8 s are rated up |
| 👎 Not this | phrases and pairs from the last ~8 s are rated down; the next motion is regenerated straight away |
| ⭐ Save favorite | stores the exact setup; the AI can recall it by name |
| nothing | phrases that played through count as mildly OK |

**Tip:** press ❤ at the moment something feels great, not afterwards. Feedback applies to the last ~8 seconds.

The extension also learns from 🔥 I'm close and 🥂 Finished, keeps a separate style and history for each character, and remembers which phrases were playing when you finished. See Part 13 of the [User Guide](docs/USER_GUIDE.md#part-13--teaching-it-your-taste).

**Your own acts.** Besides the built-in acts, you can add your own (`head_licking`, `gag_hold`, …), each with a description. The vision model is given every act's description, plus how your own labelled examples of it move on the stroker, so it labels by your meaning rather than guessing from the name. Guided mode asks if you want to add any, and on later runs it asks for more detail about acts with few, scattered or often-mislabelled examples. Choose **Detailed** or **Very detailed** analysis for short moments: brief holds, such as a gag at the base, are recognized and kept as their own phrases. Press **S** at any time to stop; progress is saved after every slice, and the next run carries on. See [User Guide Part 9](docs/USER_GUIDE.md#your-own-acts).

**Reviewing labels.** The review page (offered after each analysis, or `python trainer.py review`) plays each video next to its labels. Click a row to jump there, fix the act, split a row to mark a short moment, add new acts, and save. It flags rows worth a look (model unsure, unusual for the act, new acts) and marks the parts you ❤'d, finished to or 👎'd in the extension. Saved labels apply to your training at once, cut exactly at your edges, and still work after you've deleted the video. Your ratings also shape each act's overall feel: stretches you liked count more, stretches you rejected count less.

**A big library on a server?** Run the trainer in Docker: it searches every folder of a share, finds each video's script wherever it is, and trains only on pairs it hasn't trained on yet. See [docs/DOCKER.md](docs/DOCKER.md).

Training adds up: every analyzed video is saved in `handy_cache`, and each build combines everything there, including videos you've deleted since. To add more, put new pairs in `training/`, run the trainer, build and re-import. Once the library is imported you can delete the videos and scripts. Keep `handy_cache`, though: it's now the only copy of that training.

Videos are recognized by their script, not their file name: a renamed video isn't analyzed twice, and a new video that reuses an old name is kept separately. When rebuilding, each act keeps phrases from the previous library (a fair share per video, up to `--max-motifs`, default 60) and adds the new videos' phrases. Save your exported taste profile as `handy-profile.json` in the `handy-adaptive` folder (or pass `--taste`): phrases you ❤'d or finished to are always kept, and phrases you 👎'd are left out. See [User Guide Part 14](docs/USER_GUIDE.md#part-14--adding-more-training-later).

## Troubleshooting

- **Labels are all one act**: the model may be ignoring the images. Try another model, more `--frames`, or label manually.
- **Motion feels robotic**: add more varied examples for that act, or press *Wilder*.
- **Motion lags behind feedback**: use *Streaming* transport (the default). *Script sync* is smoother but takes about a second to react.
- **Script sync errors**: the upload server may have changed. The extension falls back to streaming automatically. You can change the upload URL under Advanced.

### Unattended failure limit

The `auto` command defaults to stopping after three consecutive videos where at least half of three or more requested intervals returned unusable results. A valid uncertain label does not count as a failure. Set `--unusable-limit 0` or `HANDY_UNUSABLE_LIMIT=0` to keep scanning, or choose a positive limit. A broken model can then waste time across the queue. Failed analyses remain incomplete and retryable. The desktop training button has no three-video cutoff.
