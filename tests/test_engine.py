"""A hand-labeled trace built without the synthetic generator."""

from dataclasses import FrozenInstanceError, asdict, replace

import pytest

from somna.config import DEFAULT
from somna.contract import ContractChecker, observe
from somna.core import Event, Memory
from somna.engine import Session
from somna.evaluation import episodes, score
from somna.policies import REGISTRY, Rule

GOOD = '{"requires":[],"exports":["file"]}'
BAD = '{"requires":[],"exports":[]}'
PATH = "modules/cli.json"
LABELS = ["pass", "fail", "fail", "pass", "fail", "pass"]


def fixture(modules):
    previous = None
    snapshots = {}
    pairs = []
    for i, body in enumerate(modules, 1):
        files = {"README.md": "somna-example: cli --file", PATH: body}
        event = Event(
            "test",
            i,
            str(i),
            str(i - 1) if i > 1 else None,
            10 - i,
            int(i > 1),
            ("art.txt",) if i > 1 and body == modules[i - 2] else (PATH,),
            ("M",),
        )
        snapshots[str(i)] = files
        previous = observe(event, files, previous)
        pairs.append((event, previous))
    return pairs, ContractChecker(snapshots)


def run(name, modules=(GOOD, BAD, BAD, GOOD, BAD, GOOD), limit=None, checkpoint=None):
    pairs, checker = fixture(modules)
    cfg = {**DEFAULT, "budget": {"unit": "check", "limit": limit}}

    def new():
        return Session(name, cfg, 11, "test")

    session = new()
    rows = []
    for e, o in pairs:
        if checkpoint and e.ordinal == 4:
            session = new()
            session.restore(checkpoint)
        rows.append(session.step(e, o, checker, checkpoint))
    return session, rows


def logical(rows):
    return [{k: v for k, v in row.items() if k not in ("route", "memory", "check")} for row in rows]


def test_manual_trace():
    session, rows = run("investigation")
    assert [r["action"] for r in rows] == ["run", "run", "skip", "run", "run", "run"]
    assert rows[2]["outcome"] is None
    assert rows[1]["case"] == rows[2]["case"] == rows[3]["case"]
    assert rows[4]["case"] != rows[3]["case"]
    assert all(c["status"] == "closed" for c in session.cases)
    assert [r["outcome"]["result"] for r in run("always")[1]] == LABELS


@pytest.mark.parametrize("name", list(REGISTRY))
def test_prefix_invariance_and_independence(name):
    prefix = (GOOD, BAD, BAD, GOOD)
    first, rows = run(name, prefix + (BAD, BAD))
    second, other = run(name, prefix + (GOOD, GOOD))
    assert logical(rows[:4]) == logical(other[:4])
    if hasattr(first, "cases"):
        assert first.cases is not second.cases
    else:
        assert first.keys is not second.keys
    assert logical(rows) == logical(run(name, prefix + (BAD, BAD))[1])


def test_observations_are_frozen_and_filtered():
    pairs, _ = fixture([GOOD])
    o = pairs[0][1]
    assert set(asdict(o)) == {
        "ordinal",
        "paths",
        "affected",
        "complete",
        "fingerprint",
        "dependencies",
        "provenance",
    }
    with pytest.raises(FrozenInstanceError):
        o.complete = False
    assert Memory().last is None


@pytest.mark.parametrize("name", ["stateful", "investigation"])
def test_restart_continuity(tmp_path, name):
    full, expected = run(name)
    resumed, actual = run(name, checkpoint=tmp_path / "session.json")
    assert logical(actual) == logical(expected)
    assert full.checkpoint() == resumed.checkpoint()


def test_unknown_does_not_close_case():
    s, rows = run("investigation", (BAD, None, None))
    assert s.cases[0]["status"] == "unverified"
    assert s.cases[0]["last_verified"] == "1"
    assert rows[-1]["outcome"]["result"] == "unknown"
    assert [r["reason"] for r in rows[1:]] == ["incomplete", "incomplete"]


def test_reversion_reuses_only_passes():
    bodies = (GOOD, GOOD + " ", GOOD)
    assert run("investigation", bodies)[1][-1]["reason"] == "historical-pass"
    assert run("stateful", bodies)[1][-1]["action"] == "run"
    assert run("investigation", (BAD, GOOD, BAD))[1][-1]["action"] == "run"


def test_graph_invalidation():
    ((event, _),) = fixture([GOOD])[0]
    files = {
        "README.md": "somna-example: cli --file",
        PATH: '{"requires":["dep"],"exports":[]}',
        "modules/dep.json": GOOD,
    }
    before = observe(event, files)
    assert before.fingerprint != observe(event, files, version="v2").fingerprint
    files[PATH] = GOOD
    after = observe(replace(event, paths=("modules/dep.json",)), files, before)
    assert after.affected and before.fingerprint != after.fingerprint
    files[PATH] = "bad data"
    assert not observe(event, files).complete
    assert ContractChecker({"s": files}).check("s").result == "unknown"
    del files[PATH]
    assert ContractChecker({"s": files}).check("s").result == "fail"


@pytest.mark.parametrize("limit", [0, 1, 6])
def test_budget(limit):
    session, rows = run("always", limit=limit)
    assert session.remaining == 0
    assert sum(r["reserved"] for r in rows) == sum(r["settled"] for r in rows) == limit
    assert all(r["outcome"] is None and r["action"] == "defer" for r in rows[limit:])


@pytest.mark.parametrize("name,count", [("always", 2), ("never", 0), ("periodic", 1)])
def test_recall_and_overhead(name, count):
    rows = run(name)[1]
    metrics, spans = score("test", name, rows, LABELS, [dict(wall_ns=12, cpu_ns=2)] * 6)
    assert metrics["detected"] == count and metrics["missed"] == 2 - count
    assert metrics["recall"] == count / 2
    assert metrics["total_wall_ns"] == 72 + sum(
        r[k]["wall_ns"] for r in rows for k in ("route", "memory", "check")
    )
    if name == "always":
        assert spans[0]["first"] == 2 and metrics["repeat_failures"] == 1
        assert metrics["recoveries"] == 2


def test_delay_uses_first_confirmation():
    rows = run("always")[1]
    rows[1]["outcome"] = None
    m, spans = score("test", "delayed", rows, LABELS, [])
    assert spans[0]["delay"] == 1 and m["delay_median"] == 0.5


@pytest.mark.parametrize(
    "labels,count",
    [(["pass"] * 4, 0), (["fail"] * 4, 1), (["pass", "fail", "unknown", "fail", "pass"], 2)],
)
def test_no_eligible_episodes(labels, count):
    found = list(episodes(labels))
    assert len(found) == count and not any(e["eligible"] for e in found)
    rows = run("never", [GOOD] * len(labels))[1]
    assert score("test", "never", rows, labels, [])[0]["recall"] is None


def test_renamed_old_path_triggers_filter():
    o = fixture([GOOD])[0][0][1]
    renamed = replace(o, ordinal=2, paths=("README.md", "old.txt"))
    assert Rule("paths", DEFAULT, 1).decide(renamed, Memory(), None).action == "run"
