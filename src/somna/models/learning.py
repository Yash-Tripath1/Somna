"""Small checkout-local observations. No commands, paths, source text or logs."""

import json
import math
import sys
from pathlib import Path

from .. import workspace
from ..core import digest
from ..monitor import cache_root, load, persist, require

LIMIT = 4096
SCHEMA = "outcomes/1"
FEATURES = ("log_bytes", "log_files", "changed_fraction", "history", "recent_risk", "last_failed")


def vector(size, files, changed, history):
    """Only values available before execution. Keep the same scale across checkouts."""
    return [
        round(min(1, math.log2(1 + size) / 26), 6),
        round(min(1, math.log2(1 + files) / 16), 6),
        round(min(1, changed / max(1, files)), 6),
        len(history) / 16,
        round(sum(history) / (4 + len(history)), 6),
        int(bool(history and history[-1])),
    ]


def features(row):
    files = row["files"]
    return vector(
        sum(item[2] for item in files.values()), len(files), len(row["changed"]), row["outcomes"]
    )


def path(state_dir, checkout):
    return cache_root(state_dir) / f"learning-{checkout}.json"


def samples(location):
    saved = load(location)
    if saved is None:
        return []
    rows = saved.get("rows")
    require(
        saved.get("schema") == SCHEMA and isinstance(rows, list) and len(rows) <= LIMIT,
        "invalid learning data",
    )
    for row in rows:
        require(
            isinstance(row, list)
            and len(row) == len(FEATURES) + 1
            and all(type(x) in (float, int) and 0 <= x <= 1 for x in row)
            and row[-1] in (0, 1),
            "invalid training example",
        )
    return rows


def record(state_dir, before, result):
    if not result["ran"] or result["status"] not in ("passed", "failed"):
        return
    location = path(state_dir, before["checkout"])
    try:
        rows = samples(location)
        rows.append([*features(before), int(result["status"] == "failed")])
        persist(location, dict(schema=SCHEMA, rows=rows[-LIMIT:]))
    except (OSError, ValueError) as exc:
        print(f"somna: learning data not saved: {exc}", file=sys.stderr)


def add_command(commands):
    cmd = commands.add_parser("learn", help="inspect outcomes or train a checkout-local model")
    cmd.add_argument("--train", type=Path, metavar="FILE", help="write a new JSON model")
    cmd.add_argument("--repo", type=Path, default=Path("."))
    cmd.add_argument("--state-dir", type=Path)
    cmd.add_argument("--json", action="store_true")


def execute(args):
    checkout = digest(workspace.checkout_identity(workspace.root(args.repo)))
    rows = samples(path(args.state_dir, checkout))
    failures = sum(r[-1] for r in rows)
    summary = dict(samples=len(rows), failures=failures, passes=len(rows) - failures, limit=LIMIT)
    if args.train:
        from . import predictor

        split = 4 * len(rows) // 5
        model = predictor.fit(rows[:split], checkout)
        summary.update(training=split, holdout=predictor.evaluate(model, rows[split:]))
        predictor.save(args.train, model)
    if args.json:
        print(json.dumps(summary, sort_keys=True))
    else:
        print(f"{len(rows)} local observations | {failures} failures | limit {LIMIT}")
        if args.train:
            print(f"Trained on {split} examples. Later observations:", summary["holdout"])
    return 0
