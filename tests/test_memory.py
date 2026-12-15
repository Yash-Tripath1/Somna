from itertools import product

import pytest

from somna.config import DEFAULT
from somna.contract import ContractChecker, observe
from somna.core import Event, Observation, Outcome
from somna.engine import Session
from somna.policies import PERSISTENT


class Oracle:
    def check(self, snapshot, target):
        return Outcome(
            snapshot,
            target,
            {"F": "fail", "G": "fail", "?": "unknown", "U": "unknown"}.get(snapshot[-1], "pass"),
            "fixture",
            "v",
        )


def route(name, sequence, cap=4, limit=None, restart=None):
    cfg = {**DEFAULT, "cache_capacity": cap, "budget": {"limit": limit, "unit": "check"}}

    def fresh():
        return Session(name, cfg, 1, "t")

    s = fresh()
    parent = None
    rows = []
    for i, key in enumerate(sequence, 1):
        e = Event("t", i, str(i) + key, parent, i, int(i > 1), (), ())
        o = Observation(i, (), True, key != "?", key if key != "?" else None, (), "v")
        row = s.step(e, o, Oracle(), restart)
        rows.append((row["estimate"], row["action"], row["outcome"] and row["outcome"]["result"]))
        if restart:
            s = fresh()
            s.restore(restart)
        parent = e.snapshot
    return rows, s.checkpoint()


@pytest.mark.parametrize(
    ("sequence", "expected"),
    [
        ("ABA", "rrs"),
        ("AFA", "rrr"),
        ("AFG", "rrr"),
        ("AFFA", "rrsr"),
        ("AA?A", "rsrr"),
        ("ABUA", "rrrr"),
        ("AFBFA", "rrrrr"),
        ("ABAA", "rrss"),
    ],
)
def test_examples(sequence, expected):
    for name in ("investigation", "historical_cache", "bounded_cache"):
        rows, _ = route(name, sequence)
        assert "".join(step[1][0] for step in rows) == expected


@pytest.mark.parametrize("name", sorted(PERSISTENT))
def test_restart_every_prefix(tmp_path, name):
    path = tmp_path / "checkpoint"
    args = (name, "ABACAFFBAUAB?CDDFGA", 2, 13)
    assert route(*args, restart=path) == route(*args)
    state = route(*args)[1]
    if "cache" in name:
        assert "cases" not in state and "history" not in state


def test_eviction_and_refresh():
    rows, state = route("bounded_cache", "ABACBA", 2)
    assert [x[1] for x in rows] == ["run", "run", "skip", "run", "run", "run"]
    assert state["keys"] == ["B", "A"]
    assert route("bounded_cache", "ABA", 1)[0][-1][1] == "run"
    assert route("bounded_cache", "ABAC", 2)[1]["keys"] == ["A", "C"]


def test_seeded_transitions():
    # Enumeration order gives a reproducible short witness on any divergence.
    for length in range(1, 5):
        for steps in product("ABF?U", repeat=length):
            for quota in (None, 0, 2):
                sequence = "".join(steps)
                a = route("investigation", sequence, limit=quota)[0]
                b = route("stateful", sequence, limit=quota)[0]
                for name, cap, expected in [
                    ("historical_cache", 4, a),
                    ("bounded_cache", 16, a),
                    ("bounded_cache", 0, b),
                    ("case_last_only", 4, b),
                ]:
                    actual, state = route(name, sequence, cap, quota)
                    assert actual == expected, (sequence, quota, name, cap, actual, state)


def test_detection_independent_of_reduction():
    path = "modules/cli.json"
    raw = {"README.md": "somna-example: cli --file", path: '{"exports":["file"],"requires":[]}'}
    e = Event("t", 1, "s", None, 0, 0, (path,), ("A",))
    o = observe(e, raw)
    assert o.fingerprint != observe(e, raw, target="other").fingerprint
    assert o.fingerprint != observe(e, raw, version="new").fingerprint
    for text, result in [
        (None, "fail"),
        ("bad", "unknown"),
        ('{"exports":[],"requires":[]}', "fail"),
    ]:
        files = raw.copy()
        if text is None:
            del files[path]
        else:
            files[path] = text
        assert observe(e, files).fingerprint != o.fingerprint
        assert ContractChecker({"s": files}).check("s").result == result
