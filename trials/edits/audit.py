"""Audit the recorded trial, or a fresh output from replay.py."""

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import median

from replay import ARMS, PROJECTS, expected, git


def verify_history(repo, window):
    tip, package, tests = PROJECTS[window[0]["project"]]
    commits = git(repo, "rev-list", "--first-parent", "--max-count=13", tip).splitlines()[::-1]
    if commits != [row["commit"] for row in window]:
        raise ValueError("recorded commits differ from the pinned window")
    inherited = 0
    for before, row in zip(commits[:-1], window[1:], strict=True):
        raw = git(repo, "diff", "--name-only", "--no-renames", "-z", before, row["commit"])
        paths = raw.rstrip("\0").split("\0") if raw else []
        if len(paths) != row["paths"] or expected(paths, package, tests) != row["expected"]:
            raise ValueError(f"changed paths disagree at {row['commit']}")
        if "suite" in row["observed"] and not any(
            path == tests or path.startswith(tests + "/") for path in paths
        ):
            inherited += 1
    print("suite changed only through package", inherited)


def audit(path, sources):
    rows = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
    if [r["project"] for r in rows] != [p for p in PROJECTS for _ in range(13)]:
        raise ValueError("expected two complete windows in protocol order")
    errors = []
    for name, (tip, _, _) in PROJECTS.items():
        window = [r for r in rows if r["project"] == name]
        edits = window[1:]
        if sources[name]:
            print(name, "history")
            verify_history(sources[name], window)
        if window[-1]["commit"] != tip or len({r["commit"] for r in window}) != 13:
            raise ValueError(f"{name}: unexpected tip or duplicate observations")
        for index, row in enumerate(window):
            if (
                row["index"] != index
                or not row["agree"]
                or row["expected"] != row["observed"]
                or row["parsed"]["python"] != row["parsed"]["native"]
                or row["parsed"]["python"] > row["parsed"]["full"]
            ):
                errors.append(row["commit"])
        print(name, "cold ms", window[0]["ms"])
        for arm in ARMS:
            times = [r["ms"][arm] for r in edits]
            print(
                arm,
                "median ms",
                round(median(times), 2),
                "faster than full",
                sum(r["ms"][arm] < r["ms"]["full"] for r in edits),
                "parses",
                sum(r["parsed"][arm] for r in edits),
            )
        print(
            "native faster than python", sum(r["ms"]["native"] < r["ms"]["python"] for r in edits)
        )
        print("median python JSON bytes", median(r["json_bytes"]["python"] for r in edits))
        print("changes", Counter(tuple(r["observed"]) for r in edits))
        print("stable keys", sum(3 - len(r["observed"]) for r in edits), "of", 3 * len(edits))
        print(
            "findings at start",
            window[0]["issues"],
            "added",
            sum(r["added"] for r in edits),
            "cleared",
            sum(r["cleared"] for r in edits),
        )
    if errors:
        raise ValueError(f"review these observations: {errors}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "path", type=Path, nargs="?", default=Path(__file__).with_name("rows.jsonl")
    )
    for name in PROJECTS:
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    audit(args.path, vars(args))
