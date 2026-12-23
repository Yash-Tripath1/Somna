# Does Somna follow changes in larger working trees?

Across 24 commit-sized edits in Black and MkDocs, all 72 task fingerprint decisions matched the declared paths and dependency graph. **Seven edits changed the suite fingerprint through the package alone**, even though no test path changed. That is the main practical reason to declare the dependency. The external tests were never executed, so this experiment measures invalidation and monitoring cost only.

We used the [frozen protocol](https://github.com/Yash-Tripath1/Somna/commit/5009be47c93ce6985ef3760dc6d46e969ce99e11) and kept both complete windows. See [raw observations](rows.jsonl) for per-step commits, fingerprints of scan evidence, cross-reader agreement flags, task decisions, JSON sizes and timings.

## A failure before timing

A sandbox restriction prevented the first local clone. After enabling temporary local clones, the Black baseline could not produce a task plan. The initial harness obscured the error with a missing-key exception. A diagnostic retry exposed a false file replacement report. On this Windows machine Python returned mode 0o100777 by path and 0o100666 by handle for docs/make.bat. Identity, size and timestamps matched. We [fixed Windows mode handling](https://github.com/Yash-Tripath1/Somna/commit/93f5fd8b9fdb6e078bdbb37f0ea8ab0c7108f11d), verified both readers returned 100644 and restarted the original windows. No complete timed observations were available from those failed attempts. All results below are after the fix.

## What changed

| Across 12 transitions | Black | MkDocs |
|---|---:|---:|
| Stable task keys out of 36 | 17 | 14 |
| Suite invalidations through package alone | 1 | 6 |
| Changed all three tasks | 1 | 2 |
| Changed no task | 1 | 0 |
| Initial review items | 66 | 0 |
| Added or cleared items | 0 | 0 |

Both incremental readers and full parsing agreed at every baseline and transition on evidence, issues, selected changes and task keys and statuses. Black's existing review items were not triaged. Neither window demonstrated finding a new bug in either target. A stable key grants no pass by itself. Undeclared dependencies and incomplete configurations can still make reuse unsafe.

## Cost per edit

| Median elapsed ms or total parses across 12 warm edits | Black | MkDocs |
|---|---:|---:|
| Python full | 1,539 | 1,679 |
| Python incremental | 878 | 1,098 |
| Rust reader with incremental Python parsing | 540 | 738 |
| Parses per incremental arm / full | 36 / 6,301 | 15 / 1,248 |
| Median Python incremental JSON bytes | 55,903 | 19,815 |

Each incremental arm beat full parsing in 12/12 comparisons per project. Rust beat incremental Python in all 24 warm pairs. The first scans took 6,171 / 2,061 / 1,642 ms on Black and 8,751 / 1,347 / 920 ms on MkDocs in Python incremental / Rust / full order. Python ran first on both baselines, so cold measurements are order-confounded. Warm arm order rotated. Durations include discovery, scanning, task planning and state persistence. JSON byte counts exclude the newline.

Windows, Python 3.11.9, Git 2.53.0.windows.2, local optimized Rust helper. This was a single pass per snapshot on a shared machine with Somna also watching its own development checkout. Warm MkDocs Python incremental times ranged from 651 to 2,650 ms. Cross-project and cross-day comparisons are especially noisy. The [earlier Somna trial](../monitor/README.md) favored Python for warm polls. That trial used a smaller, unchanged checkout. Keep Rust optional and measure on each intended workload. These results cannot locate a universal size threshold.

## Reproduce

From the root of this report's revision on Windows, use trusted full local clones of [Black](https://github.com/psf/black) and [MkDocs](https://github.com/mkdocs/mkdocs) containing the pinned commits. The first audit needs no target clones. The second also verifies the commit order and changed paths against local Git objects. Use a fresh output filename each time.

```powershell
uv sync --locked
uv run python trials/edits/audit.py
uv run python trials/edits/audit.py --black ../black --mkdocs ../mkdocs
uv run python tools/native/build.py
uv run python trials/edits/replay.py --black ../black --mkdocs ../mkdocs --reader dist/somna-reader.exe --out results-replay.jsonl
uv run python trials/edits/audit.py results-replay.jsonl --black ../black --mkdocs ../mkdocs
```

The replay creates disposable local clones, writes a trial configuration inside each and never calls a target runner. The audit validates saved summaries. Rerun the replay to compare the evidence itself. Commit-sized edits omit intermediate saves, actual test outcomes and developer behavior.
