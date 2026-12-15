# Batch 03 · Past evidence in a real Python project

## Maintainer summary

Use one last verified key for this task. Include the static script binding and the exact resolved Python source. The older pass set and LRU 16 did no additional work avoidance. Keeping the entire TOML file in the key triggered 22 extra checks. Parsing a complete Python syntax tree for every key cost more and avoided no further checks.

## Selection and scope

We committed the [selection rule](../experiments/batch_03/selection.md), [prospective protocol](batch_03_protocol.md) and [150 ordered IDs](../experiments/batch_03/source.json) at b7eb2a1. The first candidate qualified. No fallback repository was examined. The pinned first-parent window on [pypa/build](https://github.com/pypa/build/tree/acd4701f6321b91023ed912f3719124413e0c376) runs from b1c53f93c2844ba9179994328d6e6bf6e9fd069c through acd4701f6321b91023ed912f3719124413e0c376. The excluded parent is cae435cff5a0c34236f91e341fabfbc98781a171.

We checked only whether pyproject-build names a module with a directly declared top-level function or async function under the src layout. We read Git objects without a working-tree checkout. We did not import, build, install or run the target.

**Snapshot accounting** — 150 selected → 150 applicable → 150 known passes. Zero failures, unknowns, inapplicable snapshots or censored episodes. There is no empirical estimate of real failure recall, precision on failing episodes, or detection delay. With constant labels, even a constant key would show zero conflicts on this trace.

## Results

Each run used three seeded shuffled rounds. Times are medians in milliseconds for all 150 events, including independent Git discovery and reads. Memory arms persisted an atomic JSON checkpoint at every event. Always has no checkpoint. See [both runs and the challenge](../experiments/batch_03/paired.csv) for ranges, denominators and individual arms.

| Key | Policy | Checks | Extra saved vs last | Invalid / scored | Run A ms | Run B ms | Final bytes |
|---|---|---:|---:|---:|---:|---:|---:|
| None | Always | 150 | NA | 0/0 | 1563 | 1498 | 0 |
| K0 | Last | 47 | 0 | 0/103 | 1108 | 1177 | 584 |
| K0 | LRU 16 | 47 | 0 | 0/103 | 1195 | 1125 | 1760 |
| K0 | Pass set | 47 | 0 | 0/103 | 1164 | 3099 | 3997 |
| K1 | Last | 25 | 0 | 0/125 | 988 | 1082 | 584 |
| K1 | LRU 16 | 25 | 0 | 0/125 | 1013 | 998 | 1760 |
| K1 | Pass set | 25 | 0 | 0/125 | 1004 | 1052 | 2413 |
| K1-AST | Last | 25 | 0 | 0/125 | 2855 | 2880 | 584 |
| K1-AST | LRU 16 | 25 | 0 | 0/125 | 2789 | 2784 | 1760 |
| K1-AST | Pass set | 25 | 0 | 0/125 | 2811 | 2896 | 2413 |

K0 saw 103 adjacent equalities. Both structured variants saw 125. No key ever returned after an intervening different key. All 22 extra avoided checks follow from the declaration projection. The zero nonadjacent returns make a capacity sweep uninformative, so we stopped there. Batch 02 deliberately varied recurrence and found 190 incremental checks avoided by history across its three fresh synthetic presentations. Those gains did not transfer to this task.

## What the clocks show

K1 last state beat always in all six paired rounds. Median paired time differences (alternative minus baseline) were −601 and −415 ms. The modeled **additional** per-check crossings were −4.81 and −3.32 ms. A nonnegative extra check price therefore favors K1 over always in these rounds. At fixed key, all three memory policies have equal check counts. Increasing a uniform check price cannot reverse their timing order.

Compared with K0 last state, K1 last state won five of six rounds. The repeat had a wide range of paired differences, from −3323 to +1903 ms. Retain the observed variation. Some slow rounds affected multiple phases including Git and checkpoint writes. There were zero lock retries in either complete run. We cannot identify a single cause or promise a portable speedup. No filesystem cache flush was attempted. These are local Windows measurements. Python CPU excludes subprocess CPU. Git acquisition took about 1.86 seconds outside operational totals.

A K1-AST activation reuses that event's parse. Its apparent checker time is consequently tiny. Key preparation alone took a median 1850 and 1856 ms per last-state run, mostly doing work required by the checker. K1-AST and K1 make the same number of checks. Charging the key extraction changes the engineering decision.

## Why equality should preserve this predicate

K0 binds modes, candidate paths and absence, the complete manifest and module bytes, selected target, source root, parser and checker version. K1 replaces the full manifest with the precise binding only after ruling out unsupported or dynamic declarations. The remaining predicate reads only the resolved source and the required name. K1-AST additionally retains the entire position-free syntax tree, including statement order, identifiers and literal values. The predicate inspects only direct function nodes and names. Equal supported keys therefore preserve its answer, assuming deterministic parsing and collision resistance. The key does not scan for a matching function. Parse failures produce unknown and cannot authorize later reuse. A missing script is logged as an unknown result with a distinct not-applicable reason and excluded from known denominators.

The domain excludes dynamic exports, import behavior, decorators' effects, other installations and environment changes. Bindings support up to twelve ASCII module components and one attribute. Path and mode checks reject ambiguous layouts and symlinks. This argument cannot establish equivalence for general code execution.

## Independent checks and counterexample

I checked the preselected commits with Git ls-tree and show independently of the adapter.

| Ordinal | Commit prefix | Manifest blob | Source blob | Expected |
|---:|---|---|---|---|
| 1 | b1c53f93 | aead470d | 58dc8294 | pass |
| 75 | 0208860a | e9383606 | c7d24205 | pass |
| 150 | acd4701f | 98306d64 | 23cff023 | pass |

All three declare build.__main__:entrypoint, resolve to a single regular src/build/__main__.py and contain a direct entrypoint definition. The last uses dotted TOML syntax. All matched exhaustive replay.

The separate 21-commit challenge had three eligible episodes and one censored episode. The supported keys detected all three eligible onsets. The deliberately lossy fixture key ignored Python source. At ordinal 8 it reused ordinal 1's pass after main disappeared. The failure persisted at 9 and resolved at 10 without detection. The minimal witness is an unchanged binding and two module versions, one defining main and the next defining only gone. Across the challenge the lossy strategy had two conflicting keys, four false-pass reuses and two missed eligible episodes. It is disqualified and unavailable on real histories.

## Reproducibility and decision

The isolated 66bba99 baseline passed 58 tests and reproduced both published hashes. The original Batch 03 timing attempt stopped during a Windows checkpoint replacement. See [A01](../experiments/batch_03/amendments.md). The two complete measurements used the engine at 838260e. The subsequent report and audit consume those frozen logs. No checker, window or policy changed between complete measurements. Both independently validated against Git with logical SHA-256 `e98a53066fdb13d9a29472836c96fad95dc6e21b17fd6a8971e59eb9bbd12849`. The logical hash includes pinned commit IDs, decisions with keys, paid outcomes and exhaustive labels. Design digests cover canonical JSON encodings of the individual file texts with normalized newlines. The archived bundles require matching final package source. See the [reproduction commands](../README.md#batch-03--evidence-on-a-real-history).

Next, freeze one independent repository with several static entry points. Compare whole-package invalidation with per-target last-state keys and per-target history on the same window. Include discovery costs and retain zero-failure windows. Keep task identity and audit trails persistent while letting each verifier retain only the evidence its own measured recurrence justifies.
