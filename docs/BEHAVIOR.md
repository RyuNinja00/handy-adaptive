# Behavior review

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

## Development only · Glimmer research companion

The owner authorized an isolated research branch and requested that the production trainer and distributed Glimmer Assistant stay independent. The baseline is Handy Adaptive 0.23.0 at 052acea. No runtime source, model request function, prompts, category definitions, device logic, trainer preferences, preservation lock or distributable archive changed. There is no automatic use of Glimmer. The test script in package.json adds the companion tests.

[Start here](../research/README.md) for data flow, credentials and rollback. A separate launcher reads analysis JSON, simulates frame schedules and writes new reports in the user's home folder. No repair, migration or inference happens in the audit. The optional authenticated connector serves only a fixed snapshot and fixed checks on loopback. Its temporary token must remain private. Branch creation is available only as a local CLI operation on the designated clean development branch.

Fresh vision trials require a separate explicit command, verified paths and a specified local model endpoint. They send decoded JPEGs and the existing first-pass classification request including the act menu and motion context. A local endpoint may itself forward data. Results stay separate from training. This does not evaluate the entire hybrid pipeline. No result is automatically accepted, learned, pushed or deployed.

To recover, close the server and remove the separate connector if used. Keep using the original trainer and existing libraries. The experiment directory and generated run folders are independent. Delete only unwanted copies. The comparison baseline remains available in Git even if main advances.
