"""Small checkout-local observations. No commands, paths, source text or logs."""

import json
import math
import sys
from pathlib import Path

from .. import workspace
from ..core import digest
from ..monitor import cache_root, load, persist, require
from . import review

LIMIT = 4096
SCHEMA = "outcomes/1"
REVIEWED = "outcomes/2"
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


def history(location):
    saved = load(location)
    if saved is None:
        return [], []
    rows = saved.get("rows")
    require(
        saved.get("schema") in (SCHEMA, REVIEWED) and isinstance(rows, list) and len(rows) <= LIMIT,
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
    cases = saved.get("cases")
    if saved["schema"] == SCHEMA:
        # Stable review handles even before the first write upgrades old data.
        cases = [
            review.case(digest([location.name, i, row])[:10], "legacy") if row[-1] else None
            for i, row in enumerate(rows)
        ]
    review.validate(rows, cases)
    return rows, cases


def samples(location):
    return history(location)[0]


def record(state_dir, before, result):
    if not result["ran"] or result["status"] not in ("passed", "failed"):
        return
    location = path(state_dir, before["checkout"])
    try:
        rows, cases = history(location)
        item = review.observe(cases, before, result)
        rows.append([*features(before), int(result["status"] == "failed")])
        persist(location, dict(schema=REVIEWED, rows=rows[-LIMIT:], cases=cases[-LIMIT:]))
        if item:
            result["review"] = review.public(item, cases[-LIMIT:])
    except (OSError, ValueError) as exc:
        print(f"somna: learning data not saved: {exc}", file=sys.stderr)


def add_command(commands):
    cmd = commands.add_parser("learn", help="inspect outcomes or train a checkout-local model")
    action = cmd.add_mutually_exclusive_group()
    action.add_argument("--train", type=Path, metavar="FILE", help="write a new JSON model")
    action.add_argument(
        "--train-regressions",
        type=Path,
        metavar="FILE",
        help="fit reviewed regressions versus observed passes",
    )
    action.add_argument(
        "--label",
        nargs=2,
        metavar=("ID", "CAUSE"),
        help="review a failure as regression, environment, flaky or unknown",
    )
    cmd.add_argument("--repo", type=Path, default=Path("."))
    cmd.add_argument("--state-dir", type=Path)
    cmd.add_argument("--json", action="store_true")


def regression_split(rows, cases, split):
    # Split first. Never use later labels to select which earlier outcomes to keep.
    train, test, seen = [], [], set()
    for i, (row, case) in enumerate(zip(rows, cases, strict=True)):
        if case:
            if case["cause"] != "regression" or not case["match"] or case["match"] in seen:
                continue
            seen.add(case["match"])
        (train if i < split else test).append(row)
    return train, test


def execute(args):
    checkout = digest(workspace.checkout_identity(workspace.root(args.repo)))
    location = path(args.state_dir, checkout)
    rows, cases = history(location)
    if args.label:
        identifier, cause = args.label
        require(cause in review.CAUSES, "use regression, environment, flaky or unknown")
        item = next((c for c in cases if c and c["id"] == identifier), None)
        require(item is not None, "unknown failure ID in this checkout")
        item["cause"] = cause
        persist(location, dict(schema=REVIEWED, rows=rows, cases=cases))
    failures = sum(r[-1] for r in rows)
    summary = dict(samples=len(rows), failures=failures, passes=len(rows) - failures, limit=LIMIT)
    summary["reviews"] = [review.public(c) for c in reversed(cases) if c]
    summary["causes"] = {k: sum(c["cause"] == k for c in summary["reviews"]) for k in review.CAUSES}
    output = args.train or args.train_regressions
    if output:
        from . import predictor

        split = 4 * len(rows) // 5
        train, test = rows[:split], rows[split:]
        if args.train_regressions:
            train, test = regression_split(rows, cases, split)
            require(
                len(train) >= 16 and {r[-1] for r in train} == {0, 1} and test,
                "need 16 eligible earlier observations including passes and reviewed "
                "regressions, plus eligible holdout data",
            )
        model = predictor.fit(train, checkout)
        if args.train_regressions:
            model["schema"] = predictor.REGRESSION
        summary.update(
            training=len(train),
            excluded=len(rows) - len(train) - len(test),
            holdout=predictor.evaluate(model, test),
        )
        predictor.save(output, model)
    if args.json:
        print(json.dumps(summary, sort_keys=True))
    else:
        print(f"{len(rows)} local observations | {failures} failures | limit {LIMIT}")
        if failures:
            print(" | ".join(f"{n} {k}" for k, n in summary["causes"].items()))
            show = [item] if args.label else summary["reviews"][:5]
            for entry in show:
                print(review.describe(entry))
        if output:
            print(f"Trained on {len(train)} examples | {summary['excluded']} excluded")
            print("Later observations", summary["holdout"])
    return 0
