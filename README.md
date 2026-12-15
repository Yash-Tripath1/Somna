# Somna

**When should a repository agent wake up?** Somna replays a Git history and measures how often a selective checker catches failures, how late it catches them, and what it spends along the way.

Version 0.1.0 is a Python research tool with a synthetic pilot. It reads committed Git objects. It never needs to build a target project, run its tests, or contact a model.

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

## Reproduce Batch 01

```sh
uv run somna experiment run experiments/batch_01/small.yaml --out results/pilot
uv run somna validate results/pilot
uv run somna report results/pilot
```

Open `results/pilot/report.html` locally. Use `report results/pilot --out copy.html` to export a verified copy. The [protocol](docs/protocol.md) explains the decision logs, evidence boundaries, accounting and exclusions.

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
