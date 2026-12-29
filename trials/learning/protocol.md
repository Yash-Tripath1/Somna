# First failure predictor

Before fitting, use the four histories and exact tips already selected in
[the risk replay](../risk/protocol.md). Split each by first-parent commit
count, taking the earliest floor(80%) for training and all later commits for
evaluation. Pool training prefixes. Keep every file from a commit on one side.
This is retrospective and within-project. The repositories have been studied
before. Do not treat the result as a test on unseen projects.

A check is one changed regular Python file, including additions. Run Ruff
0.17.7 with isolated defaults and a Python 3.11 target on the committed
bytes, without running repository code. Reuse the diagnostic label for identical
blobs, use neutral filenames, and reset file history on deletion. Record
a failure if Ruff reports any diagnostic. Labels refer to this exact lint
task, not project CI, regressions or a need to invoke a coding agent.

Use the same bounded features as local collection. Features must precede
the label. Maintain the last 16 outcomes by path, updating only after each
prediction. Keep coefficients frozen during evaluation. Compare mean squared
probability error (Brier score, lower is better) against training prevalence
and the scheduler's recent failure fraction with a denominator offset of four.
Also compare against the last observed result (training prevalence when new).
Report held-out counts, failure rates and results per project, including ties
or regressions. In mixed commits compare the first check selected by descending
model score and by current failure priority with equal costs and no dependents,
breaking ties by path. Report a separate Brier comparison on blobs absent
from all training prefixes. No latency or execution savings claim.

Fit a regularized logistic regression with standard-library Python. Show
predictions only as optional advice. Never use a predicted pass as evidence.
Keep historical lint observations separate from live checkout observations.
