# Behavior review

## Baseline 8d3f3cc • 0.20.1
The preservation suite pins the extension, device controls, specialist, hybrid rules and the original trainer prompts, schema, acceptance and request functions. It exercises real parser and export paths using synthetic data. The release check independently compares shipped files with source. A changed lock requires a review of the exact diff and explicit owner approval. This is a regression alarm, not a permissions mechanism. Branch protection and required reviewers are repository settings.

For each change document affected paths, current/default behavior, optional behavior, data writes, network use, tests, rollback and remaining uncertainty. Review all new call sites and wrappers, including those outside protected functions. No application filter, provider change, hidden prompt or category restriction is authorized by a migration.

The HSP ramp simulation now samples simulated device position every 10 ms instead of substituting zero for its maximum speed. It must observe motion and remain under the same test limit. No change to runtime playback.
