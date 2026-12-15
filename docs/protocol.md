# Batch 01 protocol and run record

## Question

On the same history, how many checks can each policy avoid while still confirming failure onsets promptly? This is a correctness pilot. No statistical superiority or equivalence test was planned.

## Inputs and boundaries

The shipped YAML selects three traces (11, 23, 41), each with 60 Git commits and eight leaf modules. Structure and edits use separate deterministic random streams. The neutral revision messages and fixed clock carry no outcomes. The generator edits notes, formatting, exports, the example and the dependency edge. Reverting content is common. The tiny language makes dependency closure unusually informative.

Replay pins HEAD, walks its first parents in ancestry order and reverses the retained window. The first diff uses the actual parent outside the window when necessary. A root uses the empty tree. Merge diffs use parent one. Both rename paths are available. Git determines rename similarity. Files outside the contract remain path metadata only. The reader accepts regular UTF-8 blobs up to 256 KiB each and 4 MiB or 4096 candidates in total. Overflow yields incomplete observations. No checkout is needed. Run against a full repository root with a trusted Git installation and trusted local Git configuration.

The only supported target is README.md. Names start with an ASCII letter and then allow letters, digits, hyphens and underscores. A single example uses literal spaces and zero or more double-dash flags. Every module declares exactly two arrays, requires and exports. The union of reachable exports must cover the flags. Data parsing is shared, but observation computes hashes and graph membership without validating flag coverage. The checker traverses the snapshot separately each time.

## Routing

All policies receive the same frozen current features, prior paid evidence where applicable, remaining quota, public routing parameters and a derived policy seed. There is no future window length or outcome label in the policy API. Trusted Python extensions run in process. This interface is an information boundary, not an OS sandbox.

| Policy | Rule |
|---|---|
| always / never | Request every snapshot or none |
| random | Draw independently by trace seed and ordinal, p = 0.25 |
| periodic | Request ordinals 1, 5, 9, … |
| paths | Request the first snapshot, then case-sensitive globs on either rename path |
| dependency | Request first, incomplete, previously incomplete or changed old/new closure |
| stateful | Request first, changed, incomplete or previously unknown inputs |
| investigation | Same rule with additional reuse of an exact historical pass when the last paid result was a pass |

A fingerprint binds checker version, target and raw text of every reachable input. Reverting to an identical closure can permit historical reuse. An unchanged failure remains known from its prior verification. Skips never confirm a new failure or close a case. A paid unknown keeps a case unverified until a later check. Checkpoints are replaced atomically after each step. Session.restore supports continuation on the same chain with identical configuration and identity. The CLI always starts a fresh run.

## Accounting and evaluation

A policy may request a run, skip or defer. A finite budget counts paid checks separately per trace and policy. Reserve one unit before an activation and settle one on return, even for unknown. A quota-denied request is deferred without retry or charge. Decision-only runs log requests with zero settlements. Their labels are absent.

The experiment seals all decisions before invoking the exhaustive reference checker. No result cache feeds the policies. The checker runs on frozen input data. The reference pass has its own timing and uses no policy quota.

* An episode is a maximal contiguous fail run. A window edge or unknown neighbor censors the adjacent episode. Primary denominators include only runs bounded on both sides by known passes. Event recall and counts of new and repeat confirmations include all known failures, even at censored boundaries.
* Episode recall is the fraction with a paid fail during the episode. Delay is the first such ordinal minus onset. The median is conditional on detection. By +1 divides detections within one commit by all eligible episodes. Misses stay in that denominator.
* Precision divides failing checks by known checks. A recovery is the next paid pass after one or more observed failures. A missing denominator produces NA. Counts pool traces. Per-trace CSVs retain the units needed for paired analysis.
* Each policy is charged the same measured observation cost, including Git discovery and diff time booked at ordinal one. Add measured routing, state management, checkpoint writes and activation time. Wall time uses perf_counter_ns. CPU uses process_time_ns and excludes child Git CPU. State bytes measure final checkpoint size. Generation, evaluation, rendering and audit are outside policy cost. No model services or monetary charges are measured.
* The frontier maximizes episode recall and minimizes paid checks. Delay is reported separately. The relative check and wall columns use the matching always policy, if present. With a capped budget this comparator is itself capped.

## Audit

The three JSONL logs preserve events and observations, ordered independent policy decisions, and exhaustive outcomes. Each directory is a run namespace. The manifest contains the effective configuration digest, source hash, environment, pinned endpoints, reference timing and file hashes. The logical hash covers the three parsed logs without timing. Validation checks hashes, reconstructs policy decisions from paid evidence, reconciles quotas, checkpoints and reference consistency, and recomputes metric tables. It requires matching package source. It does not authenticate the author or re-read external Git objects.

Use events.csv and decisions.csv for the timeline, reference_outcomes.csv for shading, episodes.csv for delay and tables/comparison.csv for the policy bars and frontier. Logs contain paths and commit IDs. Review local replay artifacts before sharing.

## Observed results

Two independent output directories validated with logical SHA-256 `76bc992bae2c7b6d1a00dab45875f092e05961449f41105862ecc68a40719e52`. The saved CSVs describe the first of these two runs on Windows, Python 3.11.9.

| Seed | Eligible | Censored | JSON checks | Investigation checks |
|---|---:|---:|---:|---:|
| 11 | 9 | 1 | 41 | 33 |
| 23 | 4 | 1 | 35 | 26 |
| 41 | 8 | 0 | 33 | 33 |

The 17-check difference came entirely from two traces. Total charged wall times in seconds were 19.46 for always, 19.79 for JSON and 19.89 for investigation. The exhaustive pass on already loaded snapshots took 4.11 ms. Repeating gave 24.88, 25.45 and 25.43 seconds respectively. The timing order between the two memory approaches changed. No robust speed advantage follows from this pilot.
