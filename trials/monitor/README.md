# Somna monitoring trial, 0.7.0 to 0.8.0

On a clean checkout of Somna 0.7.0, median warm Python poll time fell by 49.7%. Starting a fresh Python CLI process for each check reduced the relative gain to 24.0%. Keep Python as the default for this workload. The Rust helper still took longer per warm poll here. This experiment compares versions within reader, with no randomized comparison between readers.

## Same files and configuration

| Reader and operation | 0.7.0 median (ms) | 0.8.0 median (ms) | Reduction | Faster pairs |
|---|---:|---:|---:|---:|
| Python, in-process worktree poll | 232.74 | 116.97 | 49.7% | 6/6 |
| Python, CLI check | 555.89 | 422.64 | 24.0% | 6/6 |
| Rust, in-process worktree poll | 272.73 | 148.46 | 45.6% | 6/6 |
| Rust, CLI check | 559.42 | 408.52 | 27.0% | 5/6 |

[All observations](timing.json) include a 728 ms Rust CLI check on the candidate and an 892 ms one on the baseline. One warm-up per arm precedes six alternating pairs per operation. In-process timing covers inspection and planning. CLI timing includes interpreter launch, command imports, JSON serialization and capturing stdout. Instrumentation for call counts ran separately. The probe required identical commit, evidence digest, file count, links, issues and task names, statuses and fingerprints within each reader. The old configuration has three independent tasks and no recorded passes. This isolates the cost of monitoring the same inputs. It does not time graph execution.

Each worktree poll used two Git commands instead of five with either reader. Guarded Python reads fell from 166 to 95 for the same 95 distinct paths. This counts calls to the Python file reader, excluding Git's own I/O. No reuse of file digests between polls was introduced. The timings combine several changes and cannot attribute savings to any one optimization.

## Idle watcher

Three consecutive 20-second windows on the same unchanged checkout used the Python reader with a 2-second initial interval. The [idle probe](idle.py) warms state, runs each watch loop, suppresses display and caps the last sleep at the window boundary. [Raw durations](idle.json) include each inspection started within the window.

| Mode | Polls | Total wall time inside inspection |
|---|---:|---:|
| 0.7.0 fixed | 9 | 4.328 s |
| 0.8.0 fixed | 9 | 2.220 s |
| 0.8.0 maximum interval 15 s | 4 | 1.073 s |

With backoff the waits grow through 2, 4, 8 and 15 seconds. The window ends during the last wait. An edit can wait up to the configured maximum plus scan time to be reported. Fixed polling remains the default. These are single, ordered windows. Inspection times were noticeably higher here than in the paired trial. Treat this as an illustration of the cadence trade-off, with no estimate of long-run efficiency.

## During development

Somna watched its own checkout with a 3-second interval and a 15-second maximum. A source change made the scanner stale and blocked the suite. Running the suite alone left it blocked. A forced run through Somna with the native reader then passed the 32 scanner tests, lint and the 138-test suite (including the scanner tests). The runner times were 9.203, 0.109 and 46.235 seconds respectively. Adding the trial script changed only lint inputs. The next `somna run --all` reused both pytest passes, ran lint in 0.125 seconds and took 0.735 seconds overall. This illustrates selective reuse. Independent tasks could already reuse passes in 0.7.0, so it cannot establish incremental savings from dependencies.

The [dependency tests](../../tests/test_tasks.py) use a shared prerequisite, two branches, a final task and an independent task. A changed prerequisite invalidates both branches and propagates to the final task. A failure prevents descendant execution. Only declared edges and inputs are covered.

## Reproduce

Use a trusted candidate checkout at `b3b735a5e850a630bce388a4c29cb31def9c0355` or this report's revision with the same src tree. Run from its root with the trial scripts present. On Windows with Python 3.11, Git, uv and Rust available, choose fresh output paths and a sibling checkout.

```powershell
git clone --no-local --config core.autocrlf=false . ../somna-base
git -C ../somna-base checkout --detach 0a709ecd12218d0d4e2db65c1cf4ceba9cb7ea95
uv sync --locked
uv run python tools/native/build.py
uv run python trials/monitor/probe.py ../somna-base ../timing.json --reader dist/somna-reader.exe
uv run python trials/monitor/idle.py ../somna-base ../idle.json
```

Omit the build and reader option for Python alone. These scripts execute code from both trusted source trees. The reported runs used one Windows machine, Python 3.11.9 and Git 2.53.0.windows.2. Local caches, file layout, system load, checkout size and edit frequency can change the result. No CPU, energy, battery or human productivity measurements were taken.
