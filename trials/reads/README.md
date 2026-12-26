# Learning data inputs from Python tests

Somna 0.11 can learn that a test depends on value.txt even when its configuration only names the tests directory. The trade-off depends on which process opens the file. For a known filename, declaring it explicitly remains the cheapest reliable choice.

## Replay

We reused the [0.10 text-file example](../discovery/pilot.py) with real unittest processes. Each case starts in a new Git directory and follows the same four steps. Verify a passing baseline, add an unrelated Markdown note, change 42 to 17 in value.txt, then restore 42. Every step includes a forced comparison. The child variants read the same value through a Python subprocess.

| Configuration | Initial misses | Final misses | Final selection on unrelated edit |
|---|---:|---:|---|
| Untracked data, tracing off | 1 | 1 | Reused |
| Untracked data, tracing on | 0 | 0 | Reused |
| Declared data, tracing off | 0 | 0 | Reused |
| Child reads untracked data, tracing on | 1 | 0 | Reran |
| Child reads declared data, tracing on | 0 | 0 | Reran |

The [initial attempt](initial.jsonl) exposed a real blind spot. The parent process never opened the child's input. We responded by [broadening the evidence](https://github.com/Yash-Tripath1/Somna/commit/1f7e5ea2767e12166883c2f12399125d8b600c1e) to all visible working files after detecting a subprocess. The [repeat](observations.jsonl) caught each injected failure in the three traced cases. The intentionally untraced control still missed its regression. These are small constructed examples, not a real-world miss-rate estimate.

## Somna on itself

We enabled `trace_reads = true` for the suite while developing on Windows with the Rust reader and a live watcher. The [initial run](self-initial.json) identified pyproject.toml and src/somna/__main__.py beyond the suite's own direct and imported paths. The scanner prerequisite already covers both. Adding the trial harness required only lint. Selection took 0.684 seconds and forcing all checks took 83.682 seconds.

The suite also launches subprocesses. With the fallback, a fresh pass tracked 47 extra paths. Adding three files of trial data invalidated the suite and lint, while scanner evidence stayed reusable. The [second run](self-final.json) took 91.814 seconds selectively and 114.711 seconds forced. The 22.897-second difference includes normal timing variation. End-to-end shadow time was 207.19 seconds. Neither comparison missed a failure. Neither had a naturally failing reference. The edits were different, both sequences were selective first, and machine load varied. These timings illustrate workload cost, not a controlled estimate of tracing overhead. Each shadow audit pays for both arms.

For this repository the added scope was expensive and redundant for the specific in-process reads observed. We returned the everyday suite to explicit inputs plus automatic imports. Prefer tracing for focused Python checks with unclear data dependencies. Keep critical inputs explicit and use shadow verification periodically. The hook does not observe every child launch, native read or ignored file. See [scope and limits](../../docs/responsibilities.md#runtime-file-tracking).

## Reproduce

From a trusted checkout with Python 3.11, uv and Git, summarize the recorded repeat or supply a fresh output path to run all 20 comparisons.

```powershell
uv sync --locked
uv run python -m trials.reads.pilot
uv run python -m trials.reads.pilot ../reads-new.jsonl
```

For the original behavior use the same pilot with the [initial traced implementation](https://github.com/Yash-Tripath1/Somna/commit/328f732932d9f0f73531affc54a1e7eb00a2e479). For a new self-check, add `trace_reads = true` under the suite responsibility, run `uv run somna run --all --force`, edit a note under trials and run `uv run somna shadow --json` with the same state directory. Our measurements used Python 3.11.9 and the native helper via both SOMNA_TEST_READER and --reader. The full suite overlaps the scanner tests. Runner times exclude snapshots, arm times include them, and neither includes background watching.
