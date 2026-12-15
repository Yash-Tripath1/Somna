# Contributing

Run `uv sync --locked`, `uv run ruff check src tests`, `uv run ruff format --check src tests` and `uv run pytest -q -W error`. Git is required. Test fixtures create temporary local histories. Keep independent hand-labeled cases when changing the generator or checker.

## Add an in-process policy

Register a trusted factory before running a study. It receives the policy name, read-only routing settings and a derived seed. Use the immutable observation, memory view and remaining quota. The engine owns reservations. A minimal example follows.

```python
from pathlib import Path
from somna.config import DEFAULT
from somna.core import Decision
from somna.policies import register
from somna.study import run, validate


class EveryThird:
    def __init__(self, name, settings, seed):
        pass

    def decide(self, observation, memory, budget):
        due = (observation.ordinal - 1) % 3 == 0
        return Decision("run" if due else "skip", "every-third")


register("third", EveryThird)
out = Path("results/third")
run({**DEFAULT, "seeds": [11], "commits": 9, "policies": ["always", "third"]}, out)
validate(out)
```

Register the same factory when validating in a new process. Keep external policy source and version with the study. The built-in source hash covers the installed Somna modules only. Keep random choices deterministic by ordinal. Do not use hidden state, files, future events or global random draws inside decide.

When changing behavior, run the pilot twice into new directories. Compare logical hashes and report changes to denominators, budgets and costs. Keep raw local histories and scratch outputs out of version control.
