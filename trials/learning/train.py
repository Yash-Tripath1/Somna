"""Fit on chronological prefixes, evaluate once on later commits."""

import argparse
import hashlib
import json
from pathlib import Path

from somna.models import predictor
from trials.risk.replay import TIPS


def first(model, groups):
    mixed = model_hits = recent_hits = changes = 0
    for group in groups:
        rows = group["rows"]
        if len({row[-1] for row in rows}) < 2:
            continue
        # Source groups are in path order, so max keeps lexical tie breaking.
        recent = max(rows, key=lambda r: round(50 * r[5], 4))
        predicted = max(
            rows, key=lambda r: round(predictor.probability(model["weights"], r[1:-1]), 6)
        )
        mixed += 1
        model_hits += predicted[-1]
        recent_hits += recent[-1]
        changes += predicted is not recent
    return dict(
        mixed=mixed, different_first=changes, recent_hits=recent_hits, model_hits=model_hits
    )


def run(path, out):
    raw = path.read_bytes()
    groups = [json.loads(line) for line in raw.splitlines()]
    if not groups or groups.pop() != dict(complete=TIPS):
        raise ValueError("incomplete replay")
    train = [row for g in groups if g["training"] for row in g["rows"]]
    test = [g for g in groups if not g["training"]]
    seen = {row[0] for row in train}
    model = predictor.fit([row[1:] for row in train], predictor.REFERENCE)
    report = dict(
        data_sha256=hashlib.sha256(raw).hexdigest(),
        tips=TIPS,
        training=len(train),
        training_failures=model["failures"],
        results={},
    )
    for project in [*TIPS, "overall"]:
        selected = [g for g in test if project == "overall" or g["project"] == project]
        rows = [r for g in selected for r in g["rows"]]
        result = predictor.evaluate(model, [r[1:] for r in rows])
        result["first"] = first(model, selected)
        fresh = [r[1:] for r in rows if r[0] not in seen]
        result["new_blobs"] = predictor.evaluate(model, fresh) if fresh else None
        report["results"][project] = result
    out.mkdir(parents=True, exist_ok=False)
    predictor.save(out / "ruff.json", model)
    with (out / "metrics.json").open("x", encoding="utf8", newline="\n") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(report["results"]["overall"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    run(args.data, args.out)
