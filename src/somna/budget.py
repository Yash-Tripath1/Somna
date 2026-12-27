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


def outcomes(previous, key):
    if not previous or previous.get("cost_key") != key:
        return []
    values = previous.get("outcomes", [])
    if not isinstance(values, list) or not all(type(v) is bool for v in values):
        return []
    return values[-16:]


def update(values, status):
    if status not in ("passed", "failed"):
        return values
    return (values + [status == "failed"])[-16:]


def score(values, cost):
    """Shrink short failure histories toward zero. This is a priority, not a probability."""
    if cost is None:
        return None
    return sum(values) / (4 + len(values)) / max(cost, 0.001)


def choose(rows, limit, policy="oldest"):
    """Only reorder eligible audits. Execution stays in dependency order."""

    def priority(row):
        risk = (row.get("risk_score") or 0) if policy == "risk" else 0
        return (-risk, row["last"] or "", row["estimate_seconds"], row["name"])

    chosen = set()
    remaining = limit
    candidates = [r for r in rows if r["status"] == "passed" and r["estimate_seconds"] is not None]
    for row in sorted(candidates, key=priority):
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
