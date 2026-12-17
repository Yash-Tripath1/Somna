"""Post hoc probe of Python read request size on Somna's scanner files."""

import json
import platform
import statistics
import time
from pathlib import Path
from unittest.mock import patch

from somna import tasks, workspace
from somna.sources import git


def compare(repo):
    spec = tasks.config(repo)["scanner"]
    scopes = spec["inputs"] + spec["targets"]
    reference = workspace.snapshot(repo, scopes)[0]
    if not reference:
        raise ValueError("no scanner inputs")
    original = Path.open
    rows = []
    for index in range(7):
        row = {}
        for label in ["size_plus_one", "cap_plus_one"][:: (-1 if index % 2 else 1)]:

            def instrument(path, *args, request=label, **kwargs):
                stream = original(path, *args, **kwargs)
                read = stream.read

                def read_bound(size=-1):
                    return read(workspace.MAX_BYTES + 1 if request == "cap_plus_one" else size)

                stream.read = read_bound
                return stream

            with patch.object(Path, "open", instrument):
                start = time.perf_counter_ns()
                entries = workspace.snapshot(repo, scopes)[0]
                row[label] = round((time.perf_counter_ns() - start) / 1e6, 3)
            if entries != reference:
                raise ValueError("input mismatch")
        if index:
            rows.append(row)
    return dict(
        head=git(repo, "rev-parse", "HEAD").decode().strip(),
        python=platform.python_version(),
        platform=platform.platform(),
        files=len(reference),
        bytes=sum(e[2] for e in reference.values()),
        rounds_ms=rows,
        median_ms={k: round(statistics.median(row[k] for row in rows), 3) for k in rows[0]},
    )


if __name__ == "__main__":
    print(json.dumps(compare(workspace.root(Path.cwd())), indent=2))
