# Did risk ranking find failures sooner?

**No improvement in these histories.** With one optional check per commit, risk ranking changed the Markdown audit selection at 155 commits. Both policies left the same 12 failing document snapshots undetected. Keep oldest-first as the default. These histories contain too few independent failures to establish that either ranking is generally better.

## Primary replay

The [protocol](https://github.com/Yash-Tripath1/Somna/commit/f56a42e9c13338d65f571fa2aad09c59bec341b7) fixed four existing project tips and both budgets before replay. We traversed 6,665 first-parent commits in chronological order. At each step, an exhaustive link check supplied reference outcomes. Each policy could learn only from checks it executed. The experiment intentionally keyed each task by its document alone. The production scanner already rechecks local destinations on every scan.

| Project | Commits | Document snapshots | Different selections at budget 1 | Hidden failures, oldest / risk |
|---|---:|---:|---:|---:|
| [Black](https://github.com/psf/black) | 2,567 | 18,278 | 148 | 12 / 12 |
| [MkDocs](https://github.com/mkdocs/mkdocs) | 1,298 | 4,689 | 7 | 0 / 0 |
| [pipx](https://github.com/pypa/pipx) | 1,625 | 3,986 | 0 | 0 / 0 |
| [build](https://github.com/pypa/build) | 1,175 | 0 | 0 | No eligible links |

The 12 counts are repeated observations, not 12 separate bugs. All three transitions from pass to fail in unchanged documents came from [one known Black conversion](https://github.com/psf/black/commit/3dea6e363562050ae032c80a648bd88fc49381bc). Neither policy caught any immediately with one slot. With three slots both caught README.md immediately and reduced hidden failures to three document snapshots. Increasing the allowance made a difference in this incident. Changing the ranking did not. See the [per-project counts and event paths](replay.jsonl). Each event's caught array lists oldest first, then risk.

## Exploratory import check

After seeing how sparse the link events were, we added a separate workload under the same tips and budgets. We used Python's AST to check absolute from-imports of named symbols from the project's own package against files and definitions in the same tree. The importing blob was the only declared input. At one slot the two rankings differed on 67 MkDocs commits. Across 175,290 eligible file snapshots, [neither policy hid a failure](imports.jsonl) at either budget. No new failure arose in an unchanged passing importer. This is an uninformative comparison of detection ability.

The check ignores relative imports, skips unparseable importers, treats wildcard exports and unparseable providers permissively, and counts definitions even in nested scopes. Both workloads use approximate static checks. Findings need review. They do not demonstrate runtime breakage.

## Reproduction and limits

This is a scheduling simulation on real Git content. No external project code or upstream test suites ran. Costs are one unit per check, so this isolates ranking without measuring elapsed savings. The built-in CLI uses observed seconds instead. The history check includes first, middle, last and every hundredth tree against Git. Use Python 3.11 and local clones containing the pinned tips. Run in the Somna checkout with fresh output paths.

```powershell
uv sync --locked
uv run python -m trials.risk.verify
$repos = @("--black","../black","--mkdocs","../mkdocs","--pipx","../pipx","--build","../build")
uv run python -m trials.risk.replay @repos --out ../links-new.jsonl
uv run python -m trials.risk.replay @repos --imports --out ../imports-new.jsonl
```

The verifier checks summary consistency and two constructed controls. It confirms that risk ranking can help when a failure recurs and hurt when a different task fails. Only a fresh replay recomputes historical outcomes. On Somna itself, all three tasks had zero recent failures after training. A five-second risk allowance retained the ordinary decision to run stale lint and reuse scanner and suite passes. See [CLI usage](../../docs/responsibilities.md#risk-aware-audit-ranking).
