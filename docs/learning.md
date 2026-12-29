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
numeric examples and failure reviews in observation order with a checksum.
Reviews include short IDs, fixed categories and hashes for comparing task
inputs. The hashes can reveal repeated inputs. The file contains no source,
paths, environment values, task names or logs. Other Somna state and terminal
output can still contain sensitive information. Stop collection by omitting
the flag. To forget the observations, remove that learning file from the
state directory. Exported models are separate. Keep them private too.

## Review a failure

`somna learn` lists the five most recent failures. Use `--json` for all retained
IDs. Check the original runner output before deciding. With the same checkout
and state directory, replace ID in the command below.

```sh
somna learn --label ID regression
```

Use `regression` when a code change caused the failure, `environment` for a
verified external cause, or `flaky` for confirmed intermittent behavior.
Use `unknown` if uncertain or to clear a label. Repeating the command corrects
a review. Stop the collector before editing labels. A label never clears a
failed check or rewrites its original result.

The clue comes from exception headings in the last 4 KiB of runner output or
the Ruff exit code. A missing import can also be a code error. A collected
retry can show the same input fingerprint passing or failing again. A return
to the prior passing fingerprint can show `restored_pass`. Fingerprints cover
tracked inputs only. Neither observation proves the cause. Somna does not
retry, change files or restore versions for you.

New collected failures can show previous reviews sharing the same clue.
Each distinct task fingerprint has one vote. Conflicting labels, the current
fingerprint and unknown causes do not vote. Mixed, legacy and unknown clues
have no comparisons. This is descriptive feedback, separate from training.

The first collection or label upgrades v0.19 data in place. Older failures
have a legacy clue and no fingerprint. Older Somna versions cannot read the
upgraded learning file. Keep a copy first if you use both versions.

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

### Reviewed regressions

`somna learn --train-regressions ../reviewed.json` fits a separate advisory
score. Use the same `somna agent --predict ../reviewed.json` interface.
The 80/20 split comes first. Within those windows the model compares observed
passes with reviewer-confirmed regressions. It excludes other failures,
legacy failures and repeat positives for the same fingerprint. It needs
16 eligible training observations including both classes, plus eligible
holdout data. Standard `--train` still models all binary runner results.

The regression score depends on which failures people review. It is not a
calibrated probability for every change or a post-failure diagnosis.
History features still include all failures. Reviewers can learn from later
events, so holdout results are retrospective. See the
[failure replay](../trials/review/README.md) for two examples.

The model is a six-feature logistic regression with an intercept and L2
regularization. A preview attaches estimates to already ranked checks.
Local models only load in their original checkout. The [reference
model](../trials/learning/README.md) is a separate single-file lint experiment.
Use the local estimates as hypotheses. A low score does not establish safety.
