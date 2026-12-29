"""Local learning never grants evidence or executes checks by itself."""

import json

import pytest

from somna import tasks
from somna.cli import main
from somna.models import learning
from somna.sources import git


@pytest.fixture
def example(tmp_path):
    repo = tmp_path / "demo"
    repo.mkdir()
    git(repo, "init", "--template=", "-b", "main", "-q")
    (repo / "tests").mkdir()
    (repo / "somna.toml").write_text(
        '[responsibilities.private_name]\nrunner="unittest"\ntargets=["tests"]\n'
    )
    test = repo / "tests/test_private.py"
    test.write_text(
        "import unittest\nclass T(unittest.TestCase):\n def test_me(self): self.fail('secret')\n"
    )
    state = tmp_path / "state"
    return repo, state, test, ["--repo", str(repo), "--state-dir", str(state)]


def test_collection_uses_pre_run_history_and_excludes_reuse(example, capsys):
    repo, state, test, args = example
    assert main(["agent", "--collect", *args]) == 1
    assert main(["learn", *args]) == 0 and not state.exists()
    before = tasks.plan(repo, state)[0]
    assert main(["agent", "--apply", "--collect", *args]) == 2
    test.write_text(test.read_text().replace("self.fail('secret')", "pass"))
    assert main(["run", "--all", "--collect", *args]) == 0
    assert main(["run", "--all", "--collect", *args]) == 0
    assert main(["run", "--all", "--force", "--collect", *args]) == 0
    test.write_text(test.read_text() + "\n")
    assert main(["run", "--all", *args]) == 0
    capsys.readouterr()
    assert main(["learn", "--json", *args]) == 0
    assert json.loads(capsys.readouterr().out)["samples"] == 2
    location = learning.path(state, before["checkout"])
    one, two = learning.samples(location)
    assert one == [*learning.features(before), 1] and one[-2] == 0
    assert two[-2:] == [1, 0]
    assert not any(s in location.read_text() for s in ["secret", "private", str(repo)])
    assert not learning.samples(learning.path(state, "different"))


@pytest.mark.parametrize("status", ["unstable", "timeout", "unconfirmed", "blocked", "incomplete"])
def test_excludes_non_labels(tmp_path, status):
    learning.record(tmp_path, {}, dict(ran=True, status=status))
    assert not list(tmp_path.iterdir())


def test_bounded_and_corrupt_data_isolated(example, monkeypatch, capsys):
    repo, state, _, args = example
    monkeypatch.setattr(learning, "LIMIT", 2)
    before = tasks.plan(repo, state)[0]
    location = learning.path(state, before["checkout"])
    for status in ("failed", "passed", "passed"):
        learning.record(state, before, dict(ran=True, status=status))
    assert [r[-1] for r in learning.samples(location)] == [0, 0]
    location.write_text("bad")
    assert main(["run", "--all", "--collect", *args]) == 2
    assert "not saved" in capsys.readouterr().err
    assert location.read_text() == "bad"
    assert tasks.plan(repo, state)[0]["status"] == "failed"
    assert main(["learn", *args]) == 1
