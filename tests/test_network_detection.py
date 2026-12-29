import json

import pytest

from somna import reads, tasks
from somna.sources import git


@pytest.fixture
def check(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "--template=", "--object-format=sha1", "-q", "-b", "main")
    (repo / "tests").mkdir()

    def setup(body, settings='network = "detect"'):
        (repo / "tests/test_service.py").write_text(
            "import unittest, socket, sys, subprocess\nclass Probe(unittest.TestCase):\n def test_value(self):\n  "
            + body
            + "\n"
        )
        (repo / "somna.toml").write_text(
            '[responsibilities.api]\nrunner="unittest"\ntargets=["tests"]\n' + settings + "\n"
        )
        return repo, tmp_path / "state"

    return setup


@pytest.mark.parametrize("setting", ['network="detect"', "trace_reads=true"])
def test_address_lookup_live_without_address_in_state(check, setting):
    # Numeric lookup only. Reproducible without DNS, network access or an HTTP service.
    repo, state = check(
        "socket.getaddrinfo('127.0.0.1', 49317, flags=socket.AI_NUMERICHOST)", setting
    )
    for _ in range(2):
        r = tasks.run_one(repo, state, "api")
        assert r["status"] == "passed" and r["ran"] and r["live_reason"] == "socket"
        assert tasks.plan(repo, state)[0]["status"] == "stale"
    stored = json.loads(next(state.glob("task-*.json")).read_text())
    assert stored["body"]["network_signal"] == "socket"
    assert "127.0.0.1" not in str(stored)


def test_initial_failure_is_refreshable(check):
    repo, state = check("sys.audit('socket.connect', None, 'ignored')\n  self.fail('offline')")
    result = tasks.run_one(repo, state, "api")
    assert result["status"] == "failed"
    assert tasks.plan(repo, state)[0]["live_reason"] == "socket"


def test_detect_local_check_keeps_reuse(check):
    repo, state = check("self.assertEqual(1,1)")
    assert tasks.run_one(repo, state, "api")["status"] == "passed"
    assert not tasks.run_one(repo, state, "api")["ran"]


def test_detect_child_rechecks_even_without_file_tracking(check):
    repo, state = check("subprocess.run([sys.executable,'-c','pass'],check=True)")
    result = tasks.run_one(repo, state, "api")
    assert result["status"] == "passed" and result["live_reason"] == "subprocess"
    assert tasks.run_one(repo, state, "api")["ran"]


def test_missing_signal_cannot_pass(check, monkeypatch):
    repo, state = check("pass")

    def invalid(_):
        raise ValueError("missing network signal")

    monkeypatch.setattr(reads, "decode", invalid)
    assert tasks.run_one(repo, state, "api")["status"] == "unconfirmed"


def test_detected_network_inherits_through_dependencies(check):
    repo, state = check("sys.audit('socket.connect', None, 'test only')")
    with (repo / "somna.toml").open("a") as f:
        f.write(
            '[responsibilities.consumer]\nrunner="unittest"\ntargets=["tests"]\ndepends_on=["api"]\n'
        )
    for _ in range(2):
        rows = list(tasks.run_rows(repo, state, tasks.plan(repo, state), False, None))
        assert [r["live_reason"] for r in rows] == ["socket", "dependency"]
        assert all(r["ran"] and r["status"] == "passed" for r in rows)
