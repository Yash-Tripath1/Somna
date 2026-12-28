"""Explainable ordering for required checks. Never decide whether a pass is valid."""

from collections import Counter


def breakdown(choice):
    return " + ".join(f"{key} {value:g}" for key, value in choice["points"].items())


def rank(rows, attempted):
    """Rank only runnable checks. Scores are points, not probabilities."""
    waiting = Counter(name for row in rows for name in row["waiting_for"])
    choices = []
    for row in rows:
        name = row["name"]
        if row["status"] in ("passed", "blocked") or name in attempted:
            continue
        cost = row["estimate_seconds"]
        points = {
            "failures": round(50 * row["recent_failures"] / (4 + row["recent_checks"]), 4),
            "dependents": round(30 * waiting[name] / (1 + waiting[name]), 4),
            "speed": round(20 / (1 + cost), 4) if cost is not None else 0,
        }
        choices.append(
            {
                "name": name,
                "score": round(sum(points.values()), 4),
                "points": points,
                "waiting_checks": waiting[name],
                "estimate_seconds": cost,
            }
        )
    return sorted(choices, key=lambda choice: (-choice["score"], choice["name"]))
