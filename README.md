# Somna

## Catch a failing command

```sh
somna bot -- python main.py
somna bot -- python -m pytest -q
```

Run your usual trusted command after `--`. Somna forwards its output, keeps
the exit status and investigates failures automatically. Make your own fix
and repeat the same command to see what changed before it passed.
For a [five-step demonstration](docs/bot.md#monitor-a-command), run
`uv run python trials/interception/demo.py` from this checkout.

## Install the Python dependency bot

Run these commands from the root of a Python Git repository with a local `.venv`.
Keep the tool outside the environment it inspects.

```sh
uv tool install git+https://github.com/Yash-Tripath1/Somna.git
somna bot
somna bot --install
```

Somna now checks the local environment after a checkout, merge or commit. It exits
after each check. It leaves existing Git hooks alone, never installs dependencies
and never blocks a commit. Use `somna bot --remove` to disable the hooks.
See the [bot guide](docs/bot.md) for the standalone version and failure logs.

**Which checks need another run?** Somna 0.20.0 watches working files or commits, checks Python syntax, TOML and local Markdown links, and shows which configured tests or lint checks have gone stale.

## Investigate a failure

To watch Somna inspect two possible Python module origins, reject an unsupported
model lead and recheck remembered evidence, run `uv run python trials/local_llm/demo.py --compare`.
See [offline Qwen setup and limitations](trials/local_llm/README.md).

The experimental Python CLI keeps evidence across restarts. From this checkout,
run `uv sync --locked` and then try a runner disconnect followed by a login failure.

```sh
uv run somna investigate start run1 pandas/clang
uv run somna investigate observe run1 first-error runner-lost
uv run somna investigate observe run1 timing over-hour
uv run somna investigate start run2 pandas/clang
uv run somna investigate observe run2 first-error registry-login
uv run somna investigate --compare show run2
```

Supply only facts you observed. Each invocation records a step and exits.
See the [investigation guide](trials/investigation/README.md) for the offline
replay, evidence limits and latest-record comparison.

## Start in a Python project

With Somna installed in the project's Python environment, run these commands in a Git checkout.

```sh
somna init --dry-run
somna init
somna plan
```

Review the proposed paths and commands. `init` creates a starter `somna.toml` at the Git root and leaves existing files alone. It never installs dependencies or runs project tests. A plan with pending work exits 2.

In a trusted checkout, run `somna agent --apply` twice to see what can be reused. Edit a source file and run `somna plan` again to see which checks need work. See [project discovery](docs/init.md) for the portable build, unittest and custom layouts.

## Local verification agent

Run `somna agent` to see which checks need work and which one Somna would try first. It weighs recent failures, how many checks are waiting and the estimated runtime. Only the order changes. In a trusted checkout, `somna agent --apply` works through pending checks and replans after each result. Add `--watch` to keep working as files change. See the [agent guide and code map](docs/agent.md).

### Learn from check outcomes

In a trusted checkout, use `somna agent --apply --collect` to save numerical examples locally. Check progress with `somna learn`. Once both passes and failures have accumulated, you can train a [small failure predictor](docs/learning.md). Estimates are optional and never change check order or count as a pass. See the [historical lint trial](trials/learning/README.md) for the first model and its limits.

After investigating a failure, record its cause with `somna learn --label ID regression` or `somna learn --label ID environment`. Unresolved failures stay unknown. See the [Windows bug and missing dependency replay](trials/review/README.md).

### Live services and local failure hints

For a check that contacts an API, add `network = "live"` to its responsibility. Each verification batch needs a fresh result, including dependent checks. Opt-in `network = "detect"` watches Python socket activity. Neither is a firewall. See the [network guide](docs/responsibilities.md#checks-that-depend-on-live-services) and [HTTP replay](trials/network/README.md).

Failure hints use rules by default. An [optional local model](docs/local-model.md) can prioritize competing clues. The [small-model experiment](trials/triage/README.md) found strong ordering bias, so Somna withholds suggestions that change when the clues are reversed.

## Live terminal dashboard

Follow checks, inspect changed inputs and review scanner findings in a Rust terminal interface. From the Somna source directory in PowerShell with Rust and Python 3.11+ installed, run

```powershell
python tools/native/build.py --dashboard
uv run somna dashboard --ui (Resolve-Path dist/somna-ui.exe).Path
```

Press **?** for a quick guide, **n** for the next pending check, **Tab** to switch views and **q** to exit. Add `--allow-run` in a trusted project to recheck a selected task with **r** or run pending checks with **a**. Both require confirmation. See the [dashboard guide](docs/dashboard.md) for Linux paths, portable builds, keyboard controls and limits.

## Check a repository

From this checkout with Python 3.11+ and Git, build a portable scanner using only the standard library. Replace PATH with a repository directory.

```sh
python tools/portable.py somna.pyz
python somna.pyz check --repo PATH --worktree
python somna.pyz check --repo PATH --worktree --packet investigation.md
python somna.pyz watch --repo PATH --worktree --interval 2 --max-interval 15
```

Omit --worktree for committed snapshots. Check and watch never run project tests. See the [scanner guide](docs/scanner.md) and [real-world trial](trials/workflow/README.md) with a [real incident packet](trials/workflow/investigation.md).

## Optional Rust reader

Python remains the default. To try native file collection in a trusted working tree, build the [Rust helper](tools/native/README.md) with `python tools/native/build.py`. Pass its absolute path via `--reader` to `check --worktree`, `watch --worktree`, `plan` or `run`. No binary is discovered or installed automatically. Both readers feed the same Python checks and evidence rules.

## Use Somna on Somna

From a trusted checkout, try our [three responsibilities](somna.toml). Plan reads the files and shows the commands. Run executes selected tasks from the project root. It reuses prior passes when their declared inputs and runner identity match.

```sh
uv sync --locked
uv run somna plan
uv run somna run scanner lint
uv run somna run suite --with-deps
uv run somna check --worktree
```

Somna follows local Python imports for pytest and unittest by default. `somna plan --json` lists discovered paths and any reason for tracking all visible Python files. Keep data files, configuration and lockfiles in explicit inputs.

For tests that read local data, set `trace_reads = true` in a pytest or unittest responsibility. A stable successful run learns extra Git-visible inputs. Inspect `runtime_inputs` in `somna plan --json`. Detected subprocess launches broaden verification to the entire Git-visible tree. Continue declaring critical inputs and auditing with shadow. See the [file tracking trial](trials/reads/README.md) for a subprocess failure and the cost of avoiding it. See [runtime tracking and limits](docs/responsibilities.md#runtime-file-tracking).

Use `somna plan --audit-budget 5` to preview extra checks that fit an estimated five seconds. In a trusted checkout, `somna run --all --audit-budget 5` rechecks selected passes and still runs required work. See [cost-aware audits](docs/responsibilities.md#cost-aware-audits).

Try `somna plan --audit-budget 5 --audit-policy risk` to see how recent failures and measured cost change audit priority. Oldest-pass-first stays the default.

Passes are scoped to a checkout. Use `env_inputs` to track non-secret settings that affect your checks. See [checkout and environment changes](docs/responsibilities.md#checkout-and-environment-changes) before upgrading.

The suite depends on the scanner. `--with-deps` includes missing or stale prerequisites. To audit reuse in a trusted checkout, `uv run somna shadow` runs selective verification followed by forced verification. Checks can execute twice. Use `uv run somna run --all` to run all outstanding tasks. To configure pytest, unittest or Ruff on another project, see [the responsibilities guide](docs/responsibilities.md). Tests can execute arbitrary project code. Run them only in a trusted checkout.

## Findings and tools

In the final two windows Git object invalidation reduced 200 checks to 20. Keeping only the relevant script declaration cut that to 16, without a consistent timing gain. Historical passes saved zero more. The checker flagged an imported function throughout pipx. Neither project provided an observable failure onset.

- [Read the working manuscript](docs/manuscript.md) for the decision-state argument, measurements and limitations.
- [Reproduce the comparison](docs/replication.md) with the [frozen protocol](docs/comparison_protocol.md) and [commit windows](experiments/comparison/plan.json).
- [Track evidence locally](docs/local_evidence.md) using `record`, `status`, `stale`, `explain` and `prepare`. A receipt compares declared files against a user-supplied verdict. It can produce a Markdown investigation packet for manual review.

## Try it

Use Python 3.11 or newer, Git with fast-import support, and uv. From this checkout run

```sh
uv sync --locked
uv run pytest -q
uv run somna demo --out somna-demo-local
uv run somna inspect --repo somna-demo-local/example-repo
uv run somna replay --repo somna-demo-local/example-repo --policy dependency --limit 100 --checker contract_consistency
```

The demo creates a 20-commit example and a standalone report at `somna-demo-local/pilot/report.html`. Once dependencies are installed it runs offline. Omit `--out` for a unique demo directory. Each run requires a new destination.

For a full local repository, try `uv run somna replay --repo PATH --policy paths --limit 100`. This is **decision-only** by default. A run decision requests work, and the actual check count stays zero. Without a matching contract, dependency routing conservatively requests every incomplete snapshot. Shallow histories are rejected.

## Batch 03 · Evidence on a real history

On 150 pinned commits of [pypa/build](https://github.com/pypa/build/tree/acd4701f6321b91023ed912f3719124413e0c376), the exact-input last-state policy ran 47 checks. Keeping the selected static script declaration and exact Python source reduced that to 25. Older history saved zero additional checks. All snapshots passed this narrow predicate, leaving failure recall undefined. See the [findings](docs/batch_03_findings.md), [protocol](docs/batch_03_protocol.md), [source manifest](experiments/batch_03/source.json) and [paired data](experiments/batch_03/paired.csv).

Run from the checkout root with Git supporting `cat-file --batch-command`, a SHA-1 object store and CPython 3.11.9 for matching the recorded parser identity. Use fresh output paths. Once dependencies are installed, the controlled challenge runs offline.

```sh
uv sync --locked --python 3.11.9
uv run somna entry --fixture --out results/challenge
uv run somna validate results/challenge
```

Only the clone needs network access. The study pins its own history, independently of the clone's current branch tip.

```sh
git clone --no-checkout --single-branch --no-tags https://github.com/pypa/build.git results/build
uv run somna entry --repo results/build --out results/a
uv run somna entry --repo results/build --out results/b
uv run somna validate results/a --repo results/build
uv run somna validate results/b --repo results/build
uv run somna report results/a --repo results/build --out results/study.html
```

Compare the logical hashes printed by validation. Open report.html offline. Validation rereads original Git objects and independently recomputes the reference, decisions, attributions and metrics. The selected target, parser and supported scope are deliberately fixed. Do not use this as a runtime test of arbitrary packages.

Source hashes are revision-specific. Use [66bba99](https://github.com/Yash-Tripath1/Somna/tree/66bba996f948b50ef2fc11976aeb630779d0656d) to validate the archived 0.2.0 bundles. No prior configs, reference results or generator streams were changed.

## Batch 02 · What does an agent need to remember?

**A JSON set of passing fingerprints matched the investigation policy on all 1,140 snapshots.** The 960 fresh snapshots include three paired presentations of the same four independent histories. With identical labels and file paths, changing serialization moved the benefit of history from zero to 131 avoided checks per 320 snapshots. An LRU cache with 16 entries retained 185 of 190 avoided checks across the fresh variants.

Read the [findings](docs/batch_02_findings.md), [prospective protocol](docs/batch_02_protocol.md), [policy reduction](docs/policy_reduction.md) and [summary](experiments/batch_02/summary.csv).

From the checkout root, run the paired study and its audit. The first command constructs temporary Git histories. Reuse its frozen inputs for a second independent timing run.

```sh
uv run somna memory --out results/memory
uv run somna validate results/memory
uv run somna memory --inputs results/memory/inputs.jsonl --out results/repeat
uv run somna validate results/repeat
uv run somna report results/memory --out results/memory.html
```

For a single policy, add `historical_cache`, `bounded_cache` or `case_last_only` to the policies list in a copy of the Batch 01 YAML. Set `cache_capacity: 16` for bounded retention (default 4). Local replay supports the same names and `--cache-capacity`. A checker is required to acquire evidence.

## Reproduce Batch 01

```sh
uv run somna experiment run experiments/batch_01/small.yaml --out results/pilot
uv run somna validate results/pilot
uv run somna report results/pilot
```

Open `results/pilot/report.html` locally. Use `report results/pilot --out copy.html` to export a verified copy. The [protocol](docs/protocol.md) explains the decision logs, evidence boundaries, accounting and exclusions.

Validation requires matching source. To validate a directory produced with the original Batch 01 release, use a separate checkout of [312b043](https://github.com/Yash-Tripath1/Somna/tree/312b0431ae58781a9066fdf541f0d82194fe1961) with its own locked environment. The 0.2.0 candidate reproduces the original logical hash when rerunning the unchanged Batch 01 plan.

### What we observed

Three seeded histories contained 180 snapshots and 21 fully observed failure episodes. Two boundary episodes were excluded. The following counts come from the [saved comparison](experiments/batch_01/comparison.csv).

| Policy | Paid checks | Episodes detected | Median delay in commits |
|---|---:|---:|---:|
| Always | 180 | 21/21 | 0 |
| Never | 0 | 0/21 | NA |
| Random | 35 | 11/21 | 1 |
| Periodic | 45 | 13/21 | 1 |
| Paths | 132 | 21/21 | 0 |
| Dependency | 109 | 21/21 | 0 |
| Stateful JSON | 109 | 21/21 | 0 |
| Investigation | 92 | 21/21 | 0 |

The investigation policy avoided 17 checks versus last-state JSON. Both caught every eligible onset. **Fewer checks did not translate into a speedup over checking every snapshot.** Git observation dominated wall time and the checker was cheap. The synthetic generator frequently revisits a small set of inputs, which favors historical reuse. Three traces cannot establish equivalence, generalize to real repositories, or predict agent costs.

## What the checker understands

Put exactly one line such as `somna-example: cli --file` in a UTF-8 README.md. Declare `modules/cli.json` as

```json
{"requires": ["reader"], "exports": []}
```

and `modules/reader.json` as

```json
{"requires": [], "exports": ["file"]}
```

The checker follows named edges once per module, including cycles. A missing reachable module or flag fails the contract. Missing or unsupported examples and unreadable or malformed declarations yield unknown. A pass means the declaration is consistent. It says nothing about runtime behavior. Use `--budget 5` with the checker to allow at most five paid checks per trace, in addition to the separate exhaustive reference pass.

See [contributing and adding a policy](CONTRIBUTING.md), the [research plan](docs/research.md), and the [per-trace measurements](experiments/batch_01/metrics.csv). Maintainer confirmation of licensing and citation details is pending.
