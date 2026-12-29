# Same test, two different causes

On Windows with CPython 3.11.9 we ran Somna's own
[batch file permission test](https://github.com/Yash-Tripath1/Somna/commit/93f5fd8b9fdb6e078bdbb37f0ea8ab0c7108f11d)
in a temporary Git checkout. The test function and project code came from
that fix. Each scenario started with fresh verification and learning state.

| Intervention | Observed sequence | Evidence |
| --- | --- | --- |
| Restore the previous workspace.py, then put back the fix | pass → fail → pass | Unknown exception clue. Restoring earlier inputs passed. |
| Hide site packages in a child Python process, then restore access | fail → pass | Dependency clue. The same tracked inputs passed on retry. |

The historical version compared execute bits that Windows inferred from
the .bat suffix against file handle metadata. It reported a file replacement
during the scan. Reintroducing that bug reproduced the original error.
The second intervention removed access to pytest only in the child process.
Its output identified the missing package. No packages were uninstalled.

Somna left both causes unknown for review. The intervention tells
us what changed. These two cases demonstrate evidence collection, not
classification accuracy. They do not supply enough reviewed examples to
train a regression model. No replay data entered the developer's own history.

Run `uv run python -m trials.review.replay` from a trusted Somna checkout
on Windows with the fix commit and its parent available. The script runs
historical Somna code. Compare with the [recorded results](results.json).
