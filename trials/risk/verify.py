"""Check the saved summaries and both directions of a constructed scheduling trade-off."""

import json
from pathlib import Path

from trials.risk.replay import TIPS, Replay


def check_records(path):
    projects = [json.loads(line) for line in path.read_text().splitlines()]
    assert [(r["project"], r["tip"]) for r in projects] == list(TIPS.items())
    for n in ("1", "3"):
        total = [0, 0]
        for r in projects:
            assert 0 <= r["different"][n] <= r["commits"]
            for i, policy in enumerate(("oldest", "risk")):
                stats = r["budgets"][n][policy]
                assert stats["immediate"] == sum(e["caught"][n][i] for e in r["events"])
                assert 0 <= stats["hidden"] <= r["failing"] <= r["pairs"]
                assert stats["audits"] <= int(n) * r["commits"]
                assert stats["audits"] + stats["required"] <= r["pairs"]
                total[i] += stats["hidden"]
        print(
            path.name,
            n,
            "checks",
            sum(p["pairs"] for p in projects),
            "different",
            sum(p["different"][n] for p in projects),
            "hidden",
            total,
        )


def control(failure):
    result = []
    for policy in ("oldest", "risk"):
        arm = Replay(policy, 1)
        arm.step(0, {"a": ("x", False), "b": ("y", True)}, set())
        arm.step(1, {"a": ("x", False), "b": ("z", False)}, set())
        arm.step(2, {"a": ("x", failure == "a"), "b": ("z", failure == "b")}, {failure})
        result.append(arm.counts["hidden"])
    return result


if __name__ == "__main__":
    assert control("a") == [0, 1]
    assert control("b") == [1, 0]
    for file in ("replay.jsonl", "imports.jsonl"):
        check_records(Path(__file__).with_name(file))
