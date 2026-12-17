"""Paired input collection and warm worktree CLI timing on a quiet Somna checkout."""

import json
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from somna import tasks, workspace
from somna.sources import git


def measure(arms):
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
    return reference, dict(
        rounds_ms=rows,
        median_ms={k: round(statistics.median(r[k] for r in rows), 3) for k in arms},
        hybrid_wins=sum(r["hybrid"] < r["python"] for r in rows),
    )


def cli(cache, reader):
    args = [
        sys.executable,
        "-m",
        "somna",
        "check",
        "--worktree",
        "--json",
        "--state-dir",
        str(cache),
    ]
    if reader:
        args += ["--reader", str(reader)]
    proc = subprocess.run(args, capture_output=True, check=True, timeout=120)
    report = json.loads(proc.stdout)
    if report["reader"] != ("native" if reader else "python") or not report.get("responsibilities"):
        raise ValueError("unexpected reader or no plan")
    return dict(
        commit=report["commit"],
        evidence=report["evidence"],
        files=report["files"],
        links=report["links"],
        issues=report["issues"],
        tasks={t["name"]: t["fingerprint"] for t in report["responsibilities"]},
    )


def run(binary):
    repo = workspace.root(Path.cwd())
    config = tasks.config(repo)["scanner"]
    scopes = config["targets"] + config["inputs"]
    entries, inputs = measure(
        {
            "python": lambda: workspace.snapshot(repo, scopes)[0],
            "hybrid": lambda: workspace.snapshot(repo, scopes, reader=binary)[0],
        }
    )
    with tempfile.TemporaryDirectory() as tmp:
        snapshot, checks = measure(
            {
                "python": lambda: cli(Path(tmp) / "python", None),
                "hybrid": lambda: cli(Path(tmp) / "hybrid", binary),
            }
        )
    return dict(
        head=git(repo, "rev-parse", "HEAD").decode().strip(),
        platform=platform.platform(),
        python=platform.python_version(),
        collection=dict(files=len(entries), bytes=sum(e[2] for e in entries.values()), **inputs),
        cli=dict(
            files=snapshot["files"],
            links=snapshot["links"],
            tasks=sorted(snapshot["tasks"]),
            **checks,
        ),
    )


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]).resolve(strict=True)), indent=2))
