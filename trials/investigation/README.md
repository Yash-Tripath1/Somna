# Investigating one failure at a time

Use the Python installation from this checkout. The portable verification CLI and
`somna agent` keep their existing roles. Run the demonstration from the repository root.

```sh
uv run python trials/investigation/replay.py
```

The driver uses disposable databases, a fresh process per step and no external
services. To interact with your own case, pick a unique event ID and a stable,
narrow scope such as a repository, job and test family. For example, after the
two README cases, try a third failure in the same scope.

```sh
uv run somna investigate start run3 pandas/clang
uv run somna investigate observe run3 first-error runner-lost
uv run somna investigate --compare observe run3 timing over-hour
uv run somna investigate --compare show run3
```

The latest record suggests a possible registry problem. The current annotation
contradicts that suggestion. The older record makes run1 available for comparison.
Both policies still need runner telemetry. No cause is confirmed.

## Evidence and decisions

- The operator reads the job and supplies the requested category. The CLI shows
  allowed values. Use `missing` when the evidence is unavailable. A runner time
  includes queuing, measured from run creation to job end. For plotting,
  `same-seven` requires the same seven failures on the intervening sibling job.
  For imports, check the named module in the failing interpreter.
- A first error can yield an immediate action or one follow-up. The agent never
  executes commands from a report, installs packages or applies fixes. A completed
  investigation means a next step or escalation was recorded. It does not close a bug.
- The default SQLite file is `.somna-investigations.sqlite3` in the current directory.
  Use `--db PATH` before the subcommand for a separate stream. Keep real development,
  examples and evaluation in different files. IDs and facts are stored in plaintext.
  Keep names short and free of secrets. Repeating a delivery returns the original
  receipt. Correct a conflicting report with a new ID. `--json` returns both policies
  and UTC timestamps. No service or polling loop runs between invocations.
- Intake freezes the four latest finished investigations in the exact scope.
  The latest-record control sees only the newest of those notes. Both use the
  same rules, current facts and two-observation limit. Matching uses symptoms
  and available details. Similar evidence never establishes identical causes.
  Scope selection and manual categorization are real human work.
- The policy in `src/somna/inquiry.py` takes immutable notes and current observations.
  The CLI owns SQLite, timing and delivery. A later reasoner belongs behind the
  same policy boundary. There is no model or automatic log reader.

## Chronology and provenance

For replay use a fresh database and set `--at` before each subcommand to an ISO
timestamp with timezone. On `observe`, `--available` can specify a separate evidence
time. It defaults to the decision time. Future observations and backdated new
deliveries are refused. Ties use transaction order. `show` respects the time cutoff.
This relies on truthful timestamps and categories. It is not a sandbox against an
operator who edits the database or supplies a guess as a fact.

The CSV is an open selection of ten pandas **development examples** from Gate 1.
It leaves the original 20-episode sampling record and negative result unchanged.
Job links follow `https://github.com/pandas-dev/pandas/actions/runs/{run}/job/{job}`.
Run update time approximates notification availability, so P07 precedes P06.
The driver supplies only the requested observation at each step. P02 lacks an
intervening sibling check. P04 uses the [already completed sibling](https://github.com/pandas-dev/pandas/actions/runs/46316387089/job/141514120118).
No later fixes, adjudication labels or full inventory enter the agent.

The controlled import demonstration creates a real missing-module error twice
with a verified passing import between them. Its temporary file and repair are
outside the agent. The pandas disconnects are genuine recurring symptoms with
unknown causes. Neither demonstration supplies independent evaluation evidence.

The replay counts final action text differences. It does not grade correctness,
estimate savings or demonstrate a memory advantage. A separate prospective
record and independent review would be needed for that claim.
