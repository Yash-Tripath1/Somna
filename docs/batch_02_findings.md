# What does an agent actually need to remember?

## For the maintainer

Store the last paid result and fingerprint plus a set of previous passing fingerprints for this rule. Keep case histories when someone needs to review the evidence. The set chose exactly the same actions as investigation, and it used much smaller checkpoints. Whether the extra keys help depends on how often the same inputs come back.

## Evidence

The [protocol](batch_02_protocol.md) was recorded at [b152c24](https://github.com/Yash-Tripath1/Somna/commit/b152c240e0926e72e2eb009a6d95072ab59570d1) before the pilot. The [reduction](policy_reduction.md) identifies sufficient state for this one rule. Finite checks included all 780 strings of length one through four over five symbols, each under three quota settings, plus restart, eviction, invalidation and failure fixtures.

The unchanged Batch 01 experiment reproduced logical hash `76bc992bae2c7b6d1a00dab45875f092e05961449f41105862ecc68a40719e52`. The native pass set and investigation each used 33, 26 and 33 checks on those histories. Both found all 21 eligible episodes. Two were censored.

Two Batch 02 measurements on a single frozen input bundle gave logical hash `a55dbd276ac6af33b70cce3e7f927b3145a4d5be24f6c44dfe5eaed6e36ccae1`. Across 1,140 snapshots, the cache versus investigation, case-last versus last state, and LRU zero versus last state each had zero differences in requests, final actions or paid outcomes. The independent exhaustive checks found no invalid reuse. The audit reproduced decisions and checkpoints and reconciled table values. Reserved seeds remain untouched.

## Paired fresh histories

Four fresh seeds generated four event streams. Each stream appeared in three byte representations. Each setting has 320 snapshots, 90 unchanged adjacent keys, 34 eligible episodes and zero censored episodes. Every memory policy confirmed all 34 at onset. Matched variants had identical reference labels and changed paths.

| Encoding | Nonadjacent returns | Reusable returns¹ | History hits¹ | Last | LRU 1 | LRU 4 | LRU 16 | Set | Cases |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Unique whitespace | 0 | 0 | 0 | 230 | 230 | 230 | 230 | 230 | 230 |
| Mixed | 83 | 58 | 87 | 230 | 230 | 213 | 176 | 171 | 171 |
| Canonical | 190 | 122 | 171 | 230 | 230 | 175 | 99 | 99 | 99 |

¹ Measured under the pass set. Other policy columns count checks. A run of identical cached keys can yield multiple hits. Returning to the last paid key after a historical skip can avoid a check without another historical hit.

Across paired variants LRU 4 retained 72 of 190 avoided checks and LRU 16 retained 185. All five losses at capacity 16 occurred with mixed formatting. At capacity one, A-pass → B-pass → A is already a counterexample to equivalence with unbounded history. No history saved work on unique states. These three presentations of four seeds are correlated.

## Costs and limits

The [summary](../experiments/batch_02/summary.csv) gives the first run's medians and ranges in milliseconds, with thresholds in microseconds. The bundle contains both runs. The microbenchmark starts with decoded file mappings. Generation, Git discovery, loading and reference checks are separate. Policy measurements cover feature extraction on demand, routing and memory views, actual checks, updates, serialization and atomic replacement. They exclude benchmark logging and bookkeeping. CPU is process time. Disk durability excludes fsync. Peak keys count distinct historical passing fingerprints beyond the dedicated last-evidence slot.

For canonical inputs, final JSON checkpoints summed to 4,816 bytes for the set and 53,798 for investigation. Median non-check time was 686 versus 851 ms in run one and 670 versus 971 ms in run two. Their check counts match, so no constant check price changes that modeled overhead difference. Versus last state, investigation's canonical break-even was 1.05 ms per check (range 0.27–2.08) and 0.85 ms (0.14–2.97) in the repeat. The pass set's corresponding ranges crossed zero. These are descriptive paired measurements on Windows, with three shuffled rounds per run. Timing noise and the intentionally small vocabulary of eight passing declarations limit extrapolation.

The current policy does not need structured cases to decide. This neither establishes globally minimal memory nor predicts speedups on real repositories. One target, a deterministic parser and harmless whitespace variations leave out environment drift and flaky tests.

## Next experiment

Freeze one full first-parent window and one deterministic check on a real repository before looking at recurrence. Compare last state, LRU 16 and the full pass set for eligible returns, checks, detection and total cost including input discovery. Hold off on adding a model until that comparison shows a need.
