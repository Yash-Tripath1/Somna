# Local responsibilities

A responsibility names a verification command and the working files it depends on. The scanner and watcher list these tasks without executing them. Running tests is a separate, explicit action. Use a trusted repository and Python environment.

## Define a project

Use [somna init](init.md) to preview and create a starter configuration, or write somna.toml in the Git root. For a project with src, tests and pyproject.toml a minimal configuration is

```toml
[responsibilities.unit]
runner = "pytest"
targets = ["tests"]
inputs = ["src", "pyproject.toml"]
timeout = 300

[responsibilities.lint]
runner = "ruff"
targets = ["src", "tests"]
inputs = ["pyproject.toml"]
```

Use runner = "unittest" and one test directory for Python's unittest discovery. Install pytest or Ruff in the active Python environment if selected. The portable scanner uses the interpreter that launched it. See [Somna's own configuration](../somna.toml).

Use lowercase names beginning with a letter. Targets and inputs are literal repository-relative files or directory trees with forward slashes. Targets always contribute to the fingerprint. Include shared test fixtures, relevant configuration and lockfiles. There are no shell commands, globs or extra arguments in the configuration. The optional timeout is in seconds, from 1 to 3600.

## Checks that depend on live services

A stable URL or request body does not mean the response is unchanged. When a test relies on a real API, database, external process or machine state, keep its pass within one verification batch.

```toml
[responsibilities.integration]
runner = "pytest"
targets = ["tests/integration"]
network = "live"
```

`somna run --all`, a dashboard run and each active agent batch recheck live tasks. A passing result can unblock dependent tasks during the same batch. Their passes expire too, including indirect dependents. Later plans show a stale live check and blocked dependents until it passes again. Use `--with-deps` to include prerequisites when running a named task. Unrelated local checks can still be reused. A shadow comparison runs two independent batches, so it may call the service twice.

A watch session is driven by local changes by default. To detect a server-only change, start a new verification batch or explicitly enable [limited idle refreshes](agent.md#checking-for-service-changes-while-idle). Only run integration checks against endpoints you intend to contact, especially for paid or state-changing requests. This setting controls reuse, not network access.

### Detecting network activity

For Python tests, set `network = "detect"` to track a live dependency after a socket connection, address lookup, datagram send, HTTP connection attempt or observed child launch. The parent cannot see the child's network activity, so even an offline subprocess costs a rerun in this mode. It works independently of file tracing. Plain `trace_reads = true` also detects direct socket activity, but retains its existing whole-tree fallback for subprocesses unless you add `network = "detect"`. Upgrading requires one fresh pass for previously traced checks.

The CPython audit hook records a flag, never the request, response, host or credentials. Runner output remains separate and can contain sensitive information. A missing or malformed observation cannot produce a reusable pass. Inspect `live_reason` in plan JSON for `declared`, `socket`, `subprocess` or `dependency`.

Detection can overcount local sockets and lookups. It can miss native code, inherited connections, paths not taken on the observed run, or activity outside the instrumented process. Use `network = "live"` for known integrations. Leave both settings off for fully local checks, or use recorded fixtures and declare their files as inputs. [Run the local response-change experiment](../trials/network/README.md).

## Checkout and environment changes

Somna 0.14 requires a fresh verification for older task records. A path alone cannot distinguish a checkout from a different repository later placed at the same location. Somna now binds task fingerprints to the resolved root path and filesystem identities of the root and its .git entry. For a linked worktree it also fingerprints the .git pointer file. If the identity changes, the task starts new, without importing the old pass, learned inputs, timing or failure history. Plan JSON shows `reset_reason`. A missing or unsupported marker prevents planning.

These checks are best effort. Filesystems can recycle identifiers. Reusing the same directory and Git metadata while changing branches or commits intentionally keeps the same checkout identity. Somna still checks the selected inputs. It cannot detect every external change or transient edit.

To invalidate a check when a non-secret setting changes, add an optional list to the responsibility.

```toml
[responsibilities.unit]
runner = "pytest"
targets = ["tests"]
env_inputs = ["PYTEST_ADDOPTS", "APP_MODE"]
```

Names must be distinct conventional variable names, up to 64 per task. Somna distinguishes an unset variable from an empty value. Changes invalidate the pass and propagate to dependents. `somna plan --json` includes the names and `environment_changed`. Somna itself tracks the native test helper setting on the scanner so changing it also invalidates the dependent suite.

Somna stores a combined digest instead of the original values. Do not list credentials or secrets. Guesses can be checked against digests, and test output can independently expose values. Trust the configuration and local state. A path-valued setting tracks the string only. Declare relevant file contents separately.

## Python dependency discovery in 0.10

For pytest and unittest, `discovery = "imports"` is the default. The first plan after upgrading invalidates old test passes. Explicit targets, inputs and prerequisites still apply. Ruff only uses declared paths. Set `discovery = "manual"` on a test task to rely entirely on its declarations, for example to reproduce 0.9 selection. Omitting a dependency in manual mode can hide a failure.

Somna follows imports from declared Python files without executing them. It checks the repository root, src and the importing file's directory for absolute imports, follows relative imports, and includes package initializers and ancestor conftest.py files for pytest. Ambiguous local matches are included together. In plan JSON, `discovered` lists paths added beyond the task's own declarations. Some may already be covered by a prerequisite. Removal and addition of a local match both change the key.

If a reachable source cannot be parsed, exceeds 1 MiB, or shows recognized dynamic import or execution patterns, Somna tracks **all visible .py files** for that task. The `fallback` field explains why. Even in normal mode planning reads visible Python files to build the graph, within the existing 64 MiB task snapshot limit. Check and watch share the current scan's bytes and hashes with the planner. An unsupported required file blocks verification.

Static analysis can miss runtime path changes, import hooks, aliases, generated code, ignored files, plugins and non-Python inputs. It can overselect conditional imports. Keep data, runner configuration, lockfiles and unusual module roots declared. Audit with shadow mode after changing configuration.

## Runtime file tracking

Opt in separately per pytest or unittest task. For example, if a test opens value.txt but the configuration only names tests, try this in a trusted checkout.

```toml
[responsibilities.unit]
runner = "unittest"
targets = ["tests"]
trace_reads = true
```

Run `somna run unit` once, then `somna plan unit --json`. The `runtime_inputs` array lists learned paths beyond declared inputs and static discovery. Their content hashes participate in the task fingerprint and propagate to dependents. An edit or deletion invalidates a matching pass. Successful runs accumulate paths conservatively, so obsolete reads can cause extra work. A new state directory starts with no learned history. Turning tracing off changes the task key. Keep important files declared.

The runner uses an in-process CPython audit hook for open attempts with read access. Planning, checks and watching execute no tests. A traced execution snapshots the visible working tree before the runner and again on success, using the selected Python or Rust reader. Each snapshot has a 64 MiB limit. This reads even unrelated visible files, so keep tracing opt-in on large repositories. Time reported per runner excludes these snapshots. Shadow arm times include them.

A temporary report holds path digests, with a cap of 32,768 distinct in-repository observations. Only paths matched against Git-visible files enter evidence. Missing or malformed reports prevent a pass. An observed file changing between snapshots makes the run unstable. Failures cannot teach new inputs. Paths and hashes may reveal private metadata. The audit hook is diagnostic and runs inside trusted test code.

Open attempts can overestimate reads. A subprocess can open files without notifying its parent. When the hook detects a subprocess launch or fork, Somna requires the entire Git-visible tree to be stable and supported. It then tracks all visible files for that task, including subsequent additions. This conservative mode persists in the task cache and appears as `trace_workspace` in JSON. Changes to unrelated files now trigger the task. Keep the cache outside the repository or in a Git-ignored folder.

The hook cannot guarantee coverage of unobserved child processes, native I/O, ignored files, directory listings, existence checks, environment variables, files absent at both snapshots, future branches, transient edits or path aliases. Keep declaring these dependencies where possible. The hook runs in the test process only. A new state directory resets learned scope. Use `somna shadow` and regular forced checks to look for omissions.

## Everyday use

```sh
somna plan
somna run unit
somna run --all
somna watch --worktree
```

Use the names in your configuration. Somna itself uses scanner, lint and suite. The portable equivalent is `python somna.pyz plan`. Use --repo to select the project and --state-dir to isolate sessions. The same state directory must be used across plan, run and worktree checks. The default is outside the repository. Keep custom state and packets outside the tracked input trees. Stop the watcher with Ctrl+C.

Plan previews the commands. Run requires one or more names or --all. A matching pass is reused unless you specify --force. A fresh run checks the declared files again on completion. A failure cannot authorize reuse. If interrupted, the new attempt supersedes any previous pass. The last 4096 bytes of merged runner output appear in the run report. That output can contain confidential information. The cache stores status, time, file metadata and hashes. It omits the runner log.

| State | Meaning |
|---|---|
| new | No previous attempt |
| stale | Files, configuration or runner identity changed |
| passed | The last invocation succeeded with matching observed inputs |
| failed | Nonzero runner exit |
| timeout or incomplete | Runner exceeded its time limit or was interrupted |
| blocked | Missing inputs, unavailable runner or unsupported files |
| unstable | Inputs changed during the run or could not be confirmed afterward |
| unconfirmed | unittest returned success without a positive test count in its output tail |

Plan and run exit 0 when all selected responsibilities have matching passes, 2 when work remains and 1 for processing errors. Usage errors also exit 2. Check evaluates scanner findings and configuration errors separately. Pending tasks appear as context and do not change a clean check's exit code. Use --json for file lists, runner commands, status and timestamps.

## Prerequisites

Add `depends_on = ["unit"]` to another responsibility to require a current unit pass. Edges are explicit. Somna does not infer imports or track generated outputs. Missing names, duplicates and cycles are errors. Each downstream fingerprint includes the fingerprints of its direct prerequisites, carrying changes through the graph. A missing, failed or stale prerequisite blocks the task, even with `--force`. JSON reports immediate blockers in `waiting_for` and changed upstream fingerprints in `changed_dependencies`.

In Somna itself, try `somna plan suite --with-deps` and then `somna run suite --with-deps`. A named run alone never launches unselected prerequisites. With dependencies or `--all`, shared prerequisites are scheduled once, before their dependents. An identical successful rerun of a prerequisite need not invalidate dependent evidence. Keep all other inputs declared, including shared configuration files.

## Native input collection

Use [the reader guide](../tools/native/README.md) to build the optional helper. Pass the same absolute --reader path to plan or run to select it for task snapshots, including the check after execution. Configuration parsing, hashing, command selection and evidence recording stay in Python. Reuse depends on matching evidence across readers. A missing executable or invalid reply is an error. After a failed post-run read the result cannot establish a pass. The 0.7.0 fingerprint revision requires one fresh verification for earlier tasks.

## Cost-aware audits

Use an optional budget when you want an extra check on previously passing tasks. A budget is a soft allowance for rechecks. Required checks do not consume it. It is never a deadline or permission to skip stale work.

```sh
somna plan --audit-budget 5
somna run --all --audit-budget 5
somna shadow --audit-budget 5 --json
```

Plan previews decisions without executing tests. Named runs respect the same selection and dependency rules as ordinary runs. Shadow applies the budget only to the first arm and forces the reference. Omit the option for ordinary reuse. Zero keeps normal reuse and reports decisions. To train a new cache or get estimates after upgrading, run once with `--force` instead of a budget.

- **required** tasks lack a matching pass. **blocked** tasks must wait for valid inputs or prerequisites. Actual execution rechecks prerequisites after earlier runs.
- **audit** rechecks a matching pass. Candidates are considered oldest success first, breaking ties by lower estimate then task name. Only checks estimated to fit are chosen. Execution stays in dependency order.
- **reuse** retains a matching pass outside the selection. **reuse-unpriced** means there is no applicable timing history. A missed estimate can leave some allowance unused.

The estimate is the median of up to five successful task costs stored in local state for the task definition, runner environment, reader path and tracing scope. Inputs can change without resetting the model. Reused, failed and interrupted checks add no samples. Measurements include runner time, optional tracing and post-run verification. They exclude shared planning, between-task replanning, final evidence writes and CLI startup. Times on different machines or changing workloads can vary substantially.

The planner reserves predicted costs once. Before each chosen recheck the runner compares its estimate against the remaining allowance after actual prior audit costs. It never interrupts a running test to enforce the budget. A slow audit can exceed the allowance. A failing audit replaces the cached pass and can block dependent checks. Rechecking a sample cannot guarantee correctness. Declare dependencies, run periodic full verification, and use shadow comparisons to find gaps.

JSON provides `decision`, `estimate_seconds`, `cost_samples`, executed `cost_seconds` and `audit_remaining_seconds` where applicable. Runner-only time remains `seconds`. Budgeted shadow reports also give `audit_budget_seconds` and `audit_seconds`.

### Risk-aware audit ranking

Add `--audit-policy risk` to a budgeted plan, run or shadow command to prioritize checks with recent failures relative to their estimated cost. The default `--audit-policy oldest` preserves the previous ordering. Either explicit policy needs `--audit-budget`. Shadow applies ranking only in its selective arm.

Each task remembers up to 16 completed outcomes locally under the same identity as its cost history. Actual passes and failures count, including required work, rechecks and shadow references. Reuse, timeouts, interruptions and unstable results contribute no outcomes. A changed definition, runner environment, reader path or tracing scope starts a new history. Changed file contents do not reset it. Past outcomes affect optional audit priority only.

The score is failures divided by (completed checks + 4), then divided by the median estimated cost with a 0.001-second floor. The four extra observations temper small samples. This heuristic is not a calibrated failure probability. Only tasks with valid passes and known costs compete. Higher scores go first. Ties use the oldest pass, then cost and name. With no failures the order matches the default. A low-ranked or expensive check can wait indefinitely. Use periodic full verification and declare dependencies explicitly.

Inspect `recent_failures`, `recent_checks` and `risk_score` in JSON for the evidence available **before** a decision. A task can be risky because its inputs often change or its tests are flaky. Neither implies that a currently cached pass is wrong.

## Shadow verification

`somna shadow` executes every configured responsibility that needs work, then repeats with force. Use it only in a trusted checkout where running tests or lint twice is safe. Both passes share the working directory, environment and evidence store. The forced pass replaces earlier results, so a newly observed failure revokes a cached pass. Normal dependency gates still apply. Use one writer per state directory and keep inputs stable.

`--json` emits a shadow/1 report with task fingerprints, statuses, execution flags, exit codes and elapsed times. Runner logs are omitted. A missed failure means a reused pass failed when forced. A disagreement means the two executions differed. These are task-level signals. Flakiness, order and side effects can also cause differences. Inspect via `somna run NAME --force --with-deps`.

Exit 0 requires all passes. Exit 2 reports failures or disagreements. Exit 1 covers processing errors or incomplete comparisons such as timeouts, blocked tasks and observed input drift. Only complete comparisons give signed saved seconds (forced minus selected). Each arm includes planning and evidence writes. The final consistency check and command startup are outside both timers. Shadow pays both costs. Avoid running it as a permanent watcher.

## Limits of evidence

An unchanged input fingerprint can miss undeclared dependencies, ignored files, undeclared environment variables, dependency drift, external services, transient changes and flaky tests. It includes the normalized task definition, Python executable and version, platform family, runner version, file paths, modes and content hashes. It excludes ignored untracked files. Unreadable or oversized inputs prevent verification. Up to 64 MiB of selected files are hashed per planning pass. Symlinks and Windows reparse points are unsupported.

Monitoring rereads files, even when parsing is skipped. For inexpensive checks the monitoring cost can outweigh the saved execution. Run the full suite with --force before release. Run is not a sandbox. Timeouts apply to the direct process and may leave descendants. Do not run untrusted test code.
