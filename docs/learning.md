# Learning from local checks

Somna can estimate how likely a pending check is to fail. This is an
experimental numeric predictor, separate from [local language model
hints](local-model.md). It never runs, skips, reorders or approves a check.
There is no automatic retraining.

## Collect

Use these commands over the course of ordinary work in a trusted checkout.
Tests can run arbitrary project code. Collection is off unless requested.

```sh
somna agent --apply --collect
somna run --all --collect
somna learn --json
```

Use either execution command. Repeating without edits usually produces
no examples. The agent also accepts `--watch`. Keep one worker per checkout.
Use the same trusted `--state-dir` on all commands if overriding the default.
Prefer a directory outside the repository.

Each stable, required execution contributes one example. A runner result
of failed is 1, passed is 0. Failures can include environment or runner
errors. Timeouts, unstable inputs, unconfirmed results, blocked checks,
reused passes, audit and forced executions do not supply labels.
Dashboard and shadow runs do not collect. All executions can still influence
the usual recent history. Repeated attempts are correlated.

The pre-run features are log-scaled input bytes and file count, fraction
changed (capped at one), history length divided by 16, failures divided by
four plus history length, and whether the last execution failed. The
[implementation](../src/somna/models/learning.py) uses at most 16 prior
outcomes. A new check starts without history. No current runtime, output
or post-run discovery enters the features.

The local `learning-<checkout digest>.json` file holds the latest 4,096
numeric examples in observation order with a checksum. It contains no source,
paths, environment values, task names or logs. Other Somna state and terminal
output can still contain sensitive information. Stop collection by omitting
the flag. To forget the observations, remove that learning file from the
state directory. Exported models are separate. Keep them private too.

## Train and preview

```sh
somna learn --train ../somna-local.json
somna agent --predict ../somna-local.json
```

The trainer needs at least 20 observations. The earliest 80% (rounded down)
must contain at least one pass and one failure. That minimum makes fitting
possible, not reliable. The remaining observations evaluate the frozen
model. The saved file contains exactly the evaluated coefficients, with
no refit on the holdout. Use a new filename for each fit. Repeated tuning
on the same observations weakens the evaluation. Checks from one edit can
straddle the local split.

The model is a six-feature logistic regression with an intercept and L2
regularization. A preview attaches estimates to already ranked checks.
Local models only load in their original checkout. The [reference
model](../trials/learning/README.md) is a separate single-file lint experiment.
Use the local estimates as hypotheses. A low score does not establish safety.
