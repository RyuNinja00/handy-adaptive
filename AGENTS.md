# Handy Adaptive development contract

Baseline 8d3f3cc (0.20.1, fix/trainer-vision-evidence). Keep the extension and trainer usable independently.

* Work on a topic branch. Never merge to main or deploy to the owner's server or device without explicit approval.
* Preserve the adult use case, every built-in and custom category, editable descriptions, existing provider choices, model settings and user control. Never silently add a content filter, forced prompt, denial path, provider switch, fallback rewrite or category remapping. If you cannot work on a feature, say so and leave it alone.
* Ask before removing or narrowing functionality, changing default classification semantics, altering physical limits or stop behavior, migrating stored data destructively or changing architecture. Describe old and new behavior, risks, validation and rollback first.
* Keep prior caches, manual labels, preferences, ratings and library imports usable. Do not train on predictions as if they were user corrections. Preserve uncertainty, source and evidence separately. Do not send private data to new destinations or commit examples from the owner's cache.
* Keep accuracy experiments additive, visible and reversible. A new decision must carry its reason. Compare with a fixed baseline. Report accepted errors, abstentions and coverage separately. No accuracy claim from synthetic tests or unlabeled coverage.
* Before changing protected behavior, run python3 tests/preservation.py. If it fails, explain the diff and obtain owner approval before changing the lock or narrowing a test. Never regenerate the lock just to pass CI.
* Run the relevant offline tests, npm test and python3 scripts/package-release.py --check. Report skipped or blocked checks. Use simulations unless a specific live run is authorized. Record behavioral changes and rollback in docs/BEHAVIOR.md.
