"""Agent behavior on small real working trees. No wall-clock sleeps."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from somna.agent import runtime
from somna.cli import main, parser
from somna.models.priority import rank
from somna.sources import git


def row(name, cost=None, failures=0, state="stale", waiting=()):
    return dict(
        name=name,
        status=state,
        waiting_for=dict.fromkeys(waiting, "stale"),
        estimate_seconds=cost,
        recent_failures=failures,
        recent_checks=8,
    )


def test_priority_signals_and_eligibility():
    rows = [
        row("slow", 60),
        row("quick", 1),
        row("gate"),
        row("flaky", 60, 8),
        row("suite", 1, 8, "blocked", ["gate"]),
        row("done", 1, 8, "passed"),
        row("held", 1, 8),
    ]
    choices = rank(rows, {"held"})
    assert [c["name"] for c in choices] == ["flaky", "gate", "quick", "slow"]
    assert choices[1]["points"] == {"failures": 0, "dependents": 15, "speed": 0}
    assert choices[1]["waiting_checks"] == 1
    assert rank(rows[::-1], {"held"}) == choices
    assert [c["name"] for c in rank([row("z"), row("a")], set())] == ["a", "z"]


@pytest.fixture
def checkout(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "--template=", "--object-format=sha1", "-q", "-b", "main")
    for name in ("gate", "suite", "alone"):
        (repo / name).mkdir()
        (repo / name / "test_example.py").write_text(
            "import unittest\nclass Example(unittest.TestCase):\n def test_value(self): pass\n"
        )
    (repo / "somna.toml").write_text(
        "".join(
            f'[responsibilities.{n}]\nrunner="unittest"\ntargets=["{n}"]\ndiscovery="manual"\n'
            for n in ("alone", "gate", "suite")
        )
        + 'depends_on=["gate"]\n'
    )
    return repo, ["agent", "--repo", str(repo), "--state-dir", str(tmp_path / "state"), "--json"]


def test_dry_run_and_portable(checkout, tmp_path, capsys):
    _, args = checkout
    assert main(args) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["ready"][0]["name"] == "gate"
    assert list(plan["blocked"]) == ["suite"]
    archive = tmp_path / "somna.pyz"
    builder = Path(__file__).resolve().parents[1] / "tools/portable.py"
    subprocess.run([sys.executable, builder, archive], check=True)
    output = subprocess.check_output([sys.executable, "-I", archive, *args])
    assert json.loads(output) == plan
    assert not list((tmp_path / "state").glob("task-*.json"))


def test_unlock_and_reuse(checkout, capsys):
    _, args = checkout
    assert main([*args, "--apply"]) == 0
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [e["name"] for e in events if e["event"] == "result"] == ["gate", "alone", "suite"]
    assert main([*args, "--apply"]) == 0
    assert len(json.loads(capsys.readouterr().out)["current"]) == 3


class StopWatch(Exception):
    pass


def test_watch_coalesces_edits_and_holds_unchanged_failure(checkout):
    repo, flags = checkout
    args = parser().parse_args([*flags, "--apply", "--watch"])
    gate = repo / "gate/test_example.py"
    original = gate.read_text()
    gate.write_text(original.replace("pass", "self.fail('expected')"))
    polls = 0
    events = []

    def tick(_):
        nonlocal polls
        polls += 1
        if polls == 2:
            (repo / "alone/test_example.py").write_text(original + "# unrelated edit\n")
        if polls == 4:
            gate.write_text(original + "# partial\n")
        if polls == 5:
            gate.write_text(original)
        if polls == 8:
            raise StopWatch

    with pytest.raises(StopWatch):
        runtime.run(args, events.append, tick)
    results = [(e["name"], e["status"]) for e in events if e["event"] == "result"]
    assert results == [
        ("gate", "failed"),
        ("alone", "passed"),
        ("alone", "passed"),
        ("gate", "passed"),
        ("suite", "passed"),
    ]


def test_edit_immediately_after_result_gets_a_new_batch(checkout):
    repo, flags = checkout
    args = parser().parse_args([*flags, "--watch", "--apply"])
    gate = repo / "gate/test_example.py"
    events = []
    ticks = iter(range(5))

    def collect(event):
        if event["event"] == "result" and event["name"] == "gate":
            events.append(event["status"])
            if len(events) == 1:
                gate.write_text(gate.read_text().replace("pass", "self.fail('changed')"))
            else:
                raise StopWatch

    with pytest.raises(StopWatch):
        runtime.run(args, collect, lambda _: next(ticks))
    assert events == ["passed", "failed"]


def test_watch_stops_on_configuration_change(checkout):
    repo, flags = checkout
    args = parser().parse_args([*flags, "--watch", "--apply"])

    def tick(_):
        path = repo / "somna.toml"
        path.write_text(path.read_text().replace("manual", "imports"))

    with pytest.raises(ValueError, match="configuration changed"):
        runtime.run(args, lambda _: pytest.fail("no stable plan yet"), tick)


def test_self_modifying_check_stops_watch(checkout):
    repo, flags = checkout
    args = parser().parse_args([*flags, "--watch", "--apply"])
    path = repo / "gate/test_example.py"
    path.write_text(path.read_text().replace("pass", "open(__file__, 'a').write('# changed')"))
    ticks = iter(range(3))
    with pytest.raises(ValueError, match="inputs changed"):
        runtime.run(args, lambda _: None, lambda _: next(ticks))
