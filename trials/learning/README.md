# Does a tiny classifier improve failure prediction?

**Keep the existing scheduler.** Our [270-byte model](reference/ruff.json)
beat a constant forecast but lost to simply repeating the last result. On
217 held-out commits containing both passing and failing files, it ranked
a failing file first 214 times. Recent failure priority did so 216 times.
The first selection differed on 117 of the 217 commits. Two fewer hits in
these correlated histories do not establish a general disadvantage.

## Results

The [protocol](protocol.md) was committed before training. We used 8,652
changed-file observations for training (7,908 failures) and 3,434 for
evaluation (2,985 failures). The Brier score is mean squared probability
error. Lower is better. Recent uses the scheduler's failure component
rescaled to 0–1. That component was designed for ranking, not calibration.

| Later observations | Examples | Failures | Constant | Recent | Last | Model |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Black | 914 | 794 | .116106 | .275403 | .036148 | .073400 |
| MkDocs | 653 | 563 | .121516 | .098070 | .022557 | .057660 |
| pipx | 1,515 | 1,280 | .135833 | .100086 | .016823 | .058340 |
| build | 352 | 348 | .016804 | .089852 | .008565 | .008247 |
| Pooled | 3,434 | 2,985 | .115659 | .145316 | .022210 | .057084 |

On the 3,419 evaluation observations with blobs absent from training,
model error was .057180 versus .022061 for last result. See
[all measurements and dataset checksum](reference/metrics.json).
The last-result baseline uses training prevalence on first encounter.
The ranking comparison equalizes costs and has no dependency edges.
It measures which check goes first, without skipping anything.

## Interpretation

A failure means an isolated Ruff diagnostic on a changed Python file.
The high rate reflects a strict independent ruleset, including style and
modernization rules, on historical files and fixtures. Invalid inline
noqa directives warned on some build files. The collector accepts that
warning while requiring JSON diagnostics and verifying the file inventory.
No project code ran. This is not a measure of broken builds, new bugs,
project test failures or developer time saved.

The training and test periods share projects and paths. Prior labels
are available after each simulated check, including during evaluation.
File count and fraction changed are constant here and get zero weight.
The reference model only displays an estimate for Ruff checks with one
visible Python input and changed inputs. Even those can differ in rules
and context. Do not transfer these coefficients to full test suites.

## Reproduce

Use the locked environment from the Somna root, full histories containing
the [pinned tips](../risk/protocol.md), and fresh output paths. Substitute
your local repository directories.

```sh
uv sync --locked
uv run python -m trials.learning.collect --black PATH1 --mkdocs PATH2 --pipx PATH3 --build PATH4 --out observations.jsonl
uv run python -m trials.learning.train observations.jsonl fitted
```

Compare the two files in fitted with [weights](reference/ruff.json) and
[metrics](reference/metrics.json). A repeat fit on the same observations
produced byte-identical files on Windows with Python 3.11.9. For an advisory
preview, use `somna agent --predict trials/learning/reference/ruff.json`.
See [local collection and training](../../docs/learning.md) for repository-specific data.
