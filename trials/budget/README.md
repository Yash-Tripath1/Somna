# When does a paid recheck help?

Somna 0.12 lets developers spend a little extra time testing assumptions behind cached passes. The [protocol](https://github.com/Yash-Tripath1/Somna/commit/7356d027cba10e1d8375ef39d55a63f797f6e193) fixed the cases and budgets before replay.

## One known failure in Black

The [conversion](https://github.com/psf/black/commit/3dea6e363562050ae032c80a648bd88fc49381bc) removed a documentation target while README.md still linked to it. We copied the actual README and target when present at four pinned snapshots into isolated Git directories. A small unittest checks the specific link and asks whether the target exists. No Black code or Black tests were executed. We chose this incident because we knew the failure.

| Policy | Decision at conversion | Missed failures | Selected seconds across four steps | Forced seconds |
|---|---|---:|---:|---:|
| Ordinary reuse | Reuse | 1 | 4.434 | 5.544 |
| 0.01 s allowance | Reuse | 1 | 4.222 | 5.332 |
| 2 s allowance | Audit | 0 | 4.952 | 5.284 |
| Declare docs, no allowance | Required | 0 | 5.423 | 5.315 |

The first three policies deliberately omitted docs from their inputs. The 2-second policy priced the extra check at 0.881 seconds from two successful observations. It cost 0.909 seconds and caught the broken link. The smaller allowance left the same blind spot as ordinary reuse. Declaring the affected directory made a rerun mandatory, independent of cost.

In [all 16 comparisons](observations.jsonl), the reference passed on the initial snapshot and fix, and failed at the conversion and just before the fix. The reference refreshed the state in each arm. This means the next step reran after a missed failure. An unaudited cache could keep missing it. This example tests one decision boundary. It does not establish a typical miss rate or a recommended budget.

## Somna on itself

After adding the pilot and observations under trials, lint was required. The scanner and suite were priced at 43.87 and 265.09 seconds. Neither fit the 5-second allowance, so optional spend was zero. The [selected arm](self.json) took 2.819 seconds and the forced arm took 319.254 seconds. Both passed. The 316.436-second difference comes from ordinary reuse and cannot be attributed to the new policy. The full shadow command cost 324.99 seconds. The scanner tests also run inside the suite.

An additional [unchanged run](warm.json) made all three passes eligible. The policy chose lint at an estimated 1.063 seconds. Actual task cost was 1.222 seconds. The command took 5.109 seconds end to end, including overhead outside the budget. This illustrates the difference between a spending allowance and a wall-clock limit.

Use explicit inputs for known dependencies. An audit budget can occasionally catch gaps in cheap checks, but it will never pick a check priced above the allowance. Keep scheduled or manual full runs for expensive tests.

## Reproduce

Use a trusted Somna checkout and a full local [Black](https://github.com/psf/black) clone with the pinned objects. In PowerShell, the first pilot invocation audits the published observations. The second writes a fresh replay.

```powershell
uv sync --locked
uv run python -m trials.budget.pilot
uv run python -m trials.budget.pilot --black ../black --out ../black-budget.jsonl
uv run python tools/native/build.py
$env:SOMNA_TEST_READER = (Resolve-Path dist/somna-reader.exe).Path
$env:PYTHONWARNINGS = "error"
uv run somna run --all --force --reader $env:SOMNA_TEST_READER
```

For a comparable Somna edit, add a comment under trials and run `uv run somna shadow --audit-budget 5 --reader $env:SOMNA_TEST_READER --json`. The [command guide](../../docs/responsibilities.md#cost-aware-audits) describes the estimate and exclusions.

Both trials used Python 3.11.9 on Windows. Black used the Python reader, Somna used the native reader with a watcher active. The Black replay overlapped Somna's tests. System load varied. Arm times include planning and state writes but exclude command startup, final validation and the watcher. Selective verification ran first. Shadow pays for both arms, so the reported difference estimates what ordinary budgeted execution could avoid. A budget is a soft allowance for rechecks. It provides no deadline or correctness guarantee.
