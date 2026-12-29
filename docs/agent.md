# Local verification agent

The agent answers a practical question. If several checks need work, which one should run first? It uses the same task definitions and evidence as the dashboard. It runs configured tests or lint. It never edits source files itself.

## Try it

From a working tree with [somna.toml](responsibilities.md), Git and Python 3.11+, use the installed CLI or replace `somna` with `python somna.pyz`.

```sh
somna agent
somna agent --watch --interval 3
somna agent --apply
somna agent --apply --watch --json
```

The first two commands only show decisions. **Use --apply only on trusted checkouts.** Tests and their dependencies can execute arbitrary code, and watch mode can run them again after edits without asking. Keep the entire checkout trusted during a session. Run one verification worker at a time. A monitoring dashboard can stay open alongside the agent. Use matching `--state-dir`, `--reader` and environment settings to share the same evidence.

In watch mode two consecutive polls must agree on names, fingerprints and statuses before starting a batch. Polling defaults to three seconds. The agent runs one check at a time and reconsiders all checks after each result. It attempts each task at most once per batch. If a prerequisite fails, independent checks can still run. The agent holds an unchanged failure until its inputs change or you restart the agent. It stops on a detected checkout replacement, a configuration change or an unstable run where the check could not confirm its inputs. An edit after a stable result starts a new observation window. Stop with Ctrl+C.

Each JSON line is a plan, a start or a result. Plans distinguish ready, current, blocked and already attempted checks. Results can include the runner's failing output. Review before sharing. A one-shot preview exits 0 if planning succeeds. A one-shot apply exits 2 if any check lacks a current pass at the end. Operational errors exit 1.

## Checking for service changes while idle

A live service can fail or recover between edits. By default the agent makes **no extra checks when idle**. For a trusted project with safe, repeatable service tests, opt into a limited number of extra batches.

```sh
somna agent --watch --apply --refresh-live 60 --max-refreshes 2
```

This permits up to two additional batches while the checkout is idle. The first is due at least 60 seconds after the previous batch finishes. Each batch resets the timer. The poll interval can delay a run. There is no catch-up burst. Minimum delay is five seconds. With `--refresh-live` alone the allowance defaults to one extra batch. The valid range for `--max-refreshes` is 1 to 32.

The allowance covers idle batches only. It does not limit individual requests, initial work, manual runs or batches triggered by edits. A single task can make many requests. Do not enable this for checks that mutate external state or incur unacceptable costs. One timer covers all declared or detected live checks, including checks treated as live because of subprocesses, and their dependents. It can retry previously failed live checks while leaving unchanged non-live failures on hold. The agent keeps watching files after the allowance runs out. JSON `refresh` events give the remaining allowance.

## Failure hints

The agent now adds an inspection hint to failed checks. It uses local rules by default. [Optional local model triage](local-model.md) can prioritize competing clues with an explicit per-session limit. A live service check can pass for the current batch and still need a new run next time. See [network dependencies](responsibilities.md#checks-that-depend-on-live-services).

## How a check gets priority

Only runnable checks without a current pass enter the ranking. The agent adds three contributions and breaks ties alphabetically.

| Signal | Points | Reason |
| --- | --- | --- |
| Recent failures | 50 × failures / (4 + checks) | Favor checks that recently found problems. Four extra observations dampen short histories. |
| Waiting checks | 30 × waiting / (1 + waiting) | Favor prerequisites with direct dependents waiting for them. |
| Speed | 20 / (1 + seconds) | Favor fast feedback. Unknown duration earns zero speed points. |

Recent history covers up to 16 completed pass or fail outcomes. Time uses the median of up to five matching successful runs. Scores are heuristics. The weights have not been fitted or validated as optimal. A quick check with a one-second estimate and no other signals earns 10 points. A prerequisite with one waiting check and unknown duration earns 15. It goes first, then the agent replans. A different order can change time to first failure without reducing overall work.

The agent cannot waive checks, override blocked dependencies or infer the validity of a previous result from its score. The existing [optional audit policy](responsibilities.md#cost-aware-audits) remains separate.

## Code map

| Area | Location |
| --- | --- |
| Foreground agent and polling | [src/somna/agent](../src/somna/agent/runtime.py) |
| Weighted priority model | [src/somna/models](../src/somna/models/priority.py) |
| Task validity and execution | [src/somna/tasks.py](../src/somna/tasks.py) |
| Rust terminal interface and Python host | [tools/dashboard](../tools/dashboard/main.rs) and [dashboard.py](../src/somna/dashboard.py) |
| Optional Rust file reader | [tools/native](../tools/native/README.md) |
| Frozen research batches | [Research index](research.md) and the existing `experiments/` directories |
| Field trials | [Workflow](../trials/workflow/README.md) and other `trials/` directories |
| Agent regression cases | [tests/test_agent.py](../tests/test_agent.py) |
