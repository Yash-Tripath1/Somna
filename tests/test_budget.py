import argparse

import pytest

from somna import budget


def test_cost_history():
    record = dict(cost_key="a", costs=[7, 1, 1, 1, 100, 2])
    assert budget.estimate(budget.history(record, "a")) == 1
    assert budget.history(record, "b") == []
    assert budget.history({"cost_key": "a", "costs": [-1]}, "a") == []
    assert budget.estimate([]) is None


@pytest.mark.parametrize("value", ["inf", "nan", "-0.1", "bad"])
def test_reject_budget(value):
    with pytest.raises(argparse.ArgumentTypeError):
        budget.seconds(value)


def test_selection_order_and_overrun():
    def row(name, at, cost, state="passed"):
        return dict(name=name, last=at, estimate_seconds=cost, status=state)

    rows = [
        row("huge", "a", 10),
        row("late", "c", 0.1),
        row("old", "b", 1),
        row("small", "b", 0.3),
        row("first", "a", None),
        row("work", "c", 10, "stale"),
        row("wait", "a", 0.1, "blocked"),
    ]
    chosen = budget.choose(rows, 1.3)
    assert chosen == {"old", "small"}
    assert budget.choose(rows, 0) == set()
    assert [budget.decision(r, chosen, 0.5) for r in rows] == [
        "reuse",
        "reuse",
        "reuse",
        "audit",
        "reuse-unpriced",
        "required",
        "blocked",
    ]
