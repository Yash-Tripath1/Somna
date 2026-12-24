# Does Python import discovery prevent the v0.9 miss?

Yes, for the original example. In the [v0.9 control](../shadow/README.md), omitting app.py let a broken edit reuse a passing unittest. In v0.10 Somna followed `import app`, reran the task and detected the failure. The unrelated Markdown edit still reused its pass.

## Forced comparisons

We reused the unchanged [six-step generator](../shadow/controls.py) twice and added three two-step cases. All 18 comparisons completed. A miss is a cached pass contradicted by forced execution. See the [per-step records](observations.jsonl).

| Case | Forced failures | Misses | What happened |
|---|---:|---:|---|
| Declared Python module | 2 | 0 | Both source and test edits reran |
| Omitted Python module | 2 | 0 | Same decisions through static imports |
| Dynamic module lookup | 1 | 0 | Recognized importlib call broadened tracking to all visible Python files |
| Omitted text input | 1 | 1 | Only value.txt changed and selection reused the old pass |
| Declared text input | 1 | 0 | Explicit input invalidated the pass |

These are constructed cases. Their frequencies cannot estimate a real miss rate. Continue to declare data, configuration and environment lockfiles. Import discovery cannot prove completeness. A useful next test is to look for undeclared data reads in real projects before expanding automatic reuse.

## Somna watching itself

The [implementation](https://github.com/Yash-Tripath1/Somna/commit/02731960461197fc99ee4e6f6c521351767d6b03) passed 150 tests. Somna reported 31 paths inferred beyond the suite's direct declarations, overlapping its scanner prerequisite. We left the existing explicit inputs intact. After adding the pilot and its observations under trials, lint alone was stale.

The [self-check](self.json) took 0.735 s selectively, including 0.110 s for lint, versus 92.572 s forced. Both reused pytest passes were confirmed. The 91.837 s difference estimates the cost avoided by ordinary selective checking on this edit. The whole shadow command took 93.95 s. The forced suite runner alone took 78.047 s and includes scanner tests also run separately. The earlier release already supported reuse. This pair cannot isolate the speed effect of discovery. It was a single selective-first comparison on Windows with Python 3.11.9, the Rust reader and a separate watcher.

## Reproduce

Use a trusted checkout. With Python 3.11, Git, uv and Rust available, run from the root in PowerShell. The first pilot invocation summarizes saved observations. The second runs new comparisons and requires a fresh output path.

```powershell
uv sync --locked
uv run python -m trials.discovery.pilot
uv run python -m trials.discovery.pilot ../discovery-new.jsonl
uv run python tools/native/build.py
$env:SOMNA_TEST_READER = (Resolve-Path dist/somna-reader.exe).Path
$env:PYTHONWARNINGS = "error"
uv run somna run --all --force --reader $env:SOMNA_TEST_READER
```

For a comparable trial-only change, add a comment to the pilot script and run `uv run somna shadow --json --reader $env:SOMNA_TEST_READER` in the same state. Timings and fingerprints vary. See [input rules and limitations](../../docs/responsibilities.md).
