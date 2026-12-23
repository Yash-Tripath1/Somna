# Somna 0.9 shadow pilot

A scripts-only edit let Somna skip two expensive pytest commands. An implementation edit needed every task. An intentionally incomplete declaration hid a real failing assertion from normal selection. Forced verification detected it and replaced the stale pass.

## Two development observations

| Edit | Selected seconds | Forced seconds | Forced minus selected | Forced suite runner alone | Reused tasks |
|---|---:|---:|---:|---:|---|
| [Implementation and tests](implementation.json) | 198.616 | 197.072 | −1.545 | 164.031 | None |
| [Pilot scripts](harness.json) | 1.065 | 192.229 | +191.163 | 158.625 | Scanner, suite |

All six forced task outcomes passed. The two reused outcomes agreed with those checks. No naturally failing task occurred, so this cannot estimate a failure miss rate. The first difference is timing variation with no avoided work. On the second edit, selected lint took 0.250 s and the remaining 0.815 s covered discovery, planning and other overhead. The forced baseline includes lint and scanner tests that also run inside the suite. Against the suite runner alone the second difference was 157.560 s, with different coverage.

These are potential savings from ordinary selective execution. Shadow mode itself cost 397.30 and 194.29 seconds end to end, including both arms, startup and final validation. The [protocol](protocol.md) fixed selective-first order and the two cases before measurement. The same checkout, environment and cache were used for both arms. Forced checks refresh the cache. Filesystem warming, side effects, shared system load and runner variability can bias timings. Both runs used Python 3.11.9 on Windows with the Python reader, SOMNA_TEST_READER set to the native helper, warnings as errors, and a separate watcher. Watcher time is excluded.

## Controlled failures

The [control records](controls.jsonl) contain two identical six-step edit sequences on disposable unittest projects. With app.py declared, selective verification caught both injected failures and cost 0.080 seconds more overall. Without app.py declared it caught the changed failing test but **missed the source regression**. The reference ran the assertion, failed and revoked the cached pass. The next selection executed the repair. The 0.997 seconds apparently saved by this incomplete configuration include an unsafe skip.

The control is deliberately adversarial and tiny. The audit compares task outcomes, not individual failing test IDs. No claim of universal safety, speedup or developer time saved follows from these cases. Investigate undeclared inputs before broadening reuse.

## Reproduce

In a trusted clone at this revision with uv, Git, Python 3.11 and Rust available, run these commands from the repository root in PowerShell. The first script audits the included records. The second creates a fresh control log. Pick an unused output filename.

```powershell
uv sync --locked
uv run python trials/shadow/audit.py
uv run python trials/shadow/controls.py controls-new.jsonl
uv run python tools/native/build.py
$env:SOMNA_TEST_READER = (Resolve-Path dist/somna-reader.exe).Path
$env:PYTHONWARNINGS = "error"
uv run somna shadow --state-dir results/fresh-shadow --json
```

For a comparable second edit, add a comment to a trial script and repeat the shadow command with the same state. The original first measurement followed the implementation changes in [904f644](https://github.com/Yash-Tripath1/Somna/commit/904f64411a18b181874a2fac9ee919960a8b6330) with earlier 0.8 evidence. The second added controls.py and audit.py. Later report files and a task-module docstring correction change fingerprints. New timings and machine-specific fingerprints will vary. See the [command guide](../../docs/responsibilities.md) for exit codes and partial comparisons.
