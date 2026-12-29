"""A model can prioritize failure clues, never decide pass/fail or trigger work."""

import json
from queue import SimpleQueue

import pytest

from somna import dashboard, tasks
from somna.agent.diagnosis import Triage
from somna.cli import main, parser
from somna.models import local
from somna.sources import git


def failure(**override):
    return dict(
        dict(
            name="unit",
            runner="pytest",
            ran=True,
            status="failed",
            fingerprint="abc",
            live_reason=None,
            changed=["private.py"],
            environment_changed=False,
            changed_dependencies=[],
            output="KeyError in fixture",
        ),
        **override,
    )


@pytest.fixture
def requests(monkeypatch):
    calls = []

    def fake(model, port, evidence, *, reverse=False):
        calls.append((model, port, evidence.facts()))
        return dict(focus="fixture", next_check=local.ACTIONS["fixture"])

    monkeypatch.setattr(local, "suggest", fake)
    return calls


def test_no_calls_without_permission_or_need(requests):
    assert Triage().inspect(failure())["reason"] == "model_off"
    session = Triage("test")
    assert session.inspect(failure(status="passed")) is None
    assert session.inspect(failure(ran=False)) is None
    assert session.inspect(failure(status="timeout")) is None
    assert session.inspect(failure(output="opaque"))["reason"] == "no_signal"
    assert (
        session.inspect(failure(output="ModuleNotFoundError in fixture"))["focus"]
        == "ModuleNotFoundError"
    )
    assert session.inspect(failure(output="AssertionError: HTTPError"))["focus"] == "http"
    assert session.inspect(failure(runner="ruff"))["source"] == "rules"
    assert not requests


def test_budget_dedup_and_no_mutation(requests):
    result = failure()
    session = Triage("test", 12345, 2)
    assert session.inspect(result)["source"] == "model"
    assert result == failure()
    assert session.inspect(failure(changed=[]))["source"] == "session"
    assert session.inspect(failure(fingerprint="def"))["reason"] == "budget_exhausted"
    assert session.inspect(failure(output="ValueError fixture"))["reason"] == "budget_exhausted"
    assert requests == 2 * [
        (
            "test",
            12345,
            {
                "runner": "pytest",
                "signals": ["fixture", "key_error"],
                "live_service": False,
                "inputs_changed": True,
            },
        )
    ]


def test_disagreement_and_insufficient_budget(monkeypatch):
    calls = []

    def order_biased(model, port, evidence, *, reverse):
        calls.append(reverse)
        return dict(
            focus="fixture" if not reverse else "key_error", prompt_tokens=50, completion_tokens=9
        )

    monkeypatch.setattr(local, "suggest", order_biased)
    session = Triage("local", limit=3)
    result = session.inspect(failure())
    assert result["reason"] == "order_sensitive" and result["source"] == "rules"
    assert result["prompt_tokens"] == 100 and result["completion_tokens"] == 18
    assert "focus" not in result and result["model_calls"] == 2
    assert session.inspect(failure())["reason"] == "budget_exhausted"
    assert calls == [False, True]


def test_connection_failure_costs_one_attempt(monkeypatch):
    monkeypatch.setattr(local, "suggest", lambda *_, **kw: {"error": "unavailable"})
    session = Triage("local")
    assert session.inspect(failure())["reason"] == "unavailable"
    assert session.inspect(failure())["reason"] == "budget_exhausted"


@pytest.mark.parametrize(
    "flags",
    [
        ["agent", "--model", "local"],
        ["agent", "--apply", "--max-model-calls", "3"],
        ["agent", "--apply", "--model", "local", "--max-model-calls", "17"],
        ["dashboard", "--ui", "fake", "--model", "local"],
    ],
)
def test_config_rejected_before_launch(flags, requests):
    assert main(flags) == 1
    assert not requests


def test_cli_and_dashboard_preserve_failure(tmp_path, requests, capsys):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "--template=", "--object-format=sha1", "-q", "-b", "main")
    (repo / "tests").mkdir()
    (repo / "somna.toml").write_text(
        '[responsibilities.unit]\nrunner="unittest"\ntargets=["tests"]\n'
    )
    (repo / "tests/test_value.py").write_text(
        "import unittest\nclass Value(unittest.TestCase):\n def test_fixture(self):\n"
        "  raise KeyError('missing fixture PRIVATE_TOKEN')\n"
    )
    flags = ["--repo", str(repo), "--state-dir", str(tmp_path / "state"), "--model", "local"]
    assert main(["agent", "--apply", "--json", *flags]) == 2
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    result = next(r for r in events if r["event"] == "result")
    assert result["triage"]["source"] == "model" and result["status"] == "failed"
    assert "PRIVATE_TOKEN" not in str(requests)
    task_file = next((tmp_path / "state").glob("task-*.json"))
    state = json.loads(task_file.read_text())["body"]
    assert (
        state["status"] == "failed" and "triage" not in state and "PRIVATE_TOKEN" not in str(state)
    )
    opts = parser().parse_args(["dashboard", "--allow-run", "--ui", "fake", *flags])
    for source in ("Model suggestion", "Previous model suggestion"):
        queue = SimpleQueue()
        plan = tasks.plan(repo, opts.state_dir)
        dashboard.run_checks(opts, "unit", {"responsibilities": plan}, queue)
        assert queue.get_nowait() == ("busy", "unit")
        log = queue.get_nowait()[1]
        assert source in log and "\tfailed\t" in log
    assert len(requests) == 4
