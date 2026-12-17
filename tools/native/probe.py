"""Compare the current scanner responsibility's inputs, including Git and IPC."""

import json
import statistics
import sys
import time
from pathlib import Path

from somna import tasks, workspace
from somna.sources import git


def run(binary):
    repo = workspace.root(Path.cwd())
    config = tasks.config(repo)["scanner"]
    scopes = config["targets"] + config["inputs"]
    arms = {
        "python": lambda: workspace.snapshot(repo, scopes)[0],
        "hybrid": lambda: workspace.snapshot(repo, scopes, reader=binary)[0],
    }
    reference = arms["python"]()
    if not reference or arms["hybrid"]() != reference:
        raise ValueError("warm-up mismatch or empty inputs")
    rows = []
    for i in range(6):
        row = {}
        for name in list(arms)[:: (-1 if i % 2 else 1)]:
            start = time.perf_counter_ns()
            actual = arms[name]()
            row[name] = round((time.perf_counter_ns() - start) / 1e6, 3)
            if actual != reference:
                raise ValueError(f"{name} disagreed with the initial input snapshot")
        rows.append(row)
    print(
        json.dumps(
            dict(
                head=git(repo, "rev-parse", "HEAD").decode().strip(),
                files=len(reference),
                bytes=sum(e[2] for e in reference.values()),
                rounds_ms=rows,
                median_ms={k: statistics.median(r[k] for r in rows) for k in arms},
                hybrid_wins=sum(r["hybrid"] < r["python"] for r in rows),
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(strict=True))
