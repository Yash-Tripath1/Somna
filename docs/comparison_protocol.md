# Final comparison protocol

## Decision and stopping rule

Will a task-specific projection still reduce checks against a Git object baseline that defers module reads? Does pass history help after projection? Report each repository separately. The primary contrasts are checks saved by Git versus exhaustive, projection versus Git, and history versus projection. A positive count establishes work avoidance on that trace only. Disqualify a strategy on any invalid reuse. Report paired wall deltas, ranges and wins regardless of sign. Prefer the simpler rule on tied work absent consistent timing evidence. Stop after these two windows, including null, all-unknown or all-pass outcomes. No extra targets, tuning or replacement.

## Sampling

Purposive sample of two independently maintained Python CLIs outside the earlier pilot, in order [pipx](https://github.com/pypa/pipx) and [Black](https://github.com/psf/black). Chosen for recognizable console commands and expected src packaging. Checked current packaging, license declarations and src presence only. Both declare MIT and the namesake static script at the tip. Bindings are pipx.__main__:cli and black:patched_main. Ignore other targets. Freeze the most recent 100 first-parent commits per retrieved default branch, oldest first, with excluded parent in [plan.json](../experiments/comparison/plan.json). Selection used no historical outcomes, recurrence or timing. Tip compatibility can bias against failing or removed scripts. This is a convenience sample with no population estimand.

## Arms

Use Batch 03 entry/1 and its byte caps. Each event gets a fresh tree view. No quota, sharing of labels or cross-arm state.

1. Exhaustive loads the complete manifest and candidate inputs and checks every snapshot.
2. Git last uses mode and Git object identity of the manifest and resolved source, including candidate paths and absence. Cache the latest manifest resolution and re-walk candidate paths each event. Read Python content only on activation.
3. Projected last replaces manifest object identity in the decision key with the selected static binding. Same discovery and resolution costs as Git last.
4. History adds an unbounded set of paid projected passes to projected last. Only a preceding paid pass enables historical reuse. No updating last on skips.

Retain the checker, interpreter, target and layout in key scope. Require intact full SHA-1 clones. Missing declarations are inapplicable. Unsupported or indeterminate observations must never supply reusable evidence. A known unchanged failure can reuse its last verdict. Count check invocations including unknowns. Score every skip against a separate full replay. A missing, unknown or disagreeing verdict counts as invalid. Report failures by snapshot and episodes starting immediately after a known pass. Censor initial and post-unknown failure runs. Report onset detection by paid check and leave ratios undefined on empty denominators.

## Audit and timing

Independently derive expected actions and supporting paid ordinals from full byte keys K0 and K1. Check both directions of key equivalence on supported inputs. Retain every event, reason, outcome, source ordinal and measurement. Require identical decisions across rounds. Any discrepancies must be investigated and disclosed before interpreting results.

Five paired rounds per project. Shuffle four arms with Python Random(order_seed + zero-based round). Fresh Git reader and in-memory state per arm. Time wall clock from discovery through reader teardown, including routing, evidence bookkeeping and event capture. Count manifest and source blob reads together, excluding trees. Exclude clone, setup, export and audit. No checkpoint I/O in any arm. This isolates a running process, so earlier persistent timings are incomparable. No cache flushing. Repetitions describe local variability only. Record logical SHA-256 separately from timing. Publish compact results and instructions for raw reconstruction.
