"""Price optional audits independently of the validity of task evidence."""

import argparse
import math
from statistics import median


def seconds(value):
    try:
        amount = float(value)
    except ValueError:
        amount = float("nan")
    if not math.isfinite(amount) or amount < 0:
        raise argparse.ArgumentTypeError("audit budget must be finite nonnegative seconds")
    return amount


def history(previous, key):
    if not previous or previous.get("cost_key") != key:
        return []
    samples = previous.get("costs")
    if not isinstance(samples, list) or not all(
        type(x) in (int, float) and 0 < x <= 10**9 and math.isfinite(x) for x in samples
    ):
        return []
    return samples[-5:]


def estimate(samples):
    return round(median(samples), 6) if samples else None


def choose(rows, limit):
    """Prefer older passes, then cheaper ones. Execution stays in dependency order."""
    chosen = set()
    remaining = limit
    candidates = [r for r in rows if r["status"] == "passed" and r["estimate_seconds"] is not None]
    for row in sorted(
        candidates, key=lambda r: (r["last"] or "", r["estimate_seconds"], r["name"])
    ):
        cost = row["estimate_seconds"]
        if cost <= remaining:
            remaining = round(remaining - cost, 9)
            chosen.add(row["name"])
    return chosen


def decision(row, chosen, remaining):
    if row["status"] == "blocked":
        return "blocked"
    if row["status"] != "passed":
        return "required"
    if row["estimate_seconds"] is None:
        return "reuse-unpriced"
    if row["name"] in chosen and row["estimate_seconds"] <= remaining:
        return "audit"
    return "reuse"
