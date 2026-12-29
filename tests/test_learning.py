"""Local learning never grants evidence or executes checks by itself."""

import json

import pytest

from somna import tasks
from somna.cli import main
from somna.models import learning, predictor
from somna.monitor import persist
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


def corpus():
    return [[*learning.vector(100, 1, 1, [bool(i % 2)]), i % 2] for i in range(20)]


def test_model_learns_and_is_repeatable():
    rows = corpus()
    model = predictor.fit(rows, "example")
    assert model == predictor.fit(rows, "example")
    errors = predictor.evaluate(model, rows)["brier"]
    assert errors["model"] < errors["prevalence"]
    assert errors["last"] == 0
    assert model["weights"][1:5] == [0, 0, 0, 0]
    with pytest.raises(ValueError):
        predictor.fit([rows[0]] * 20, "example")


def test_chronological_training_and_advice(example, capsys):
    repo, state, _, args = example
    location = learning.path(state, tasks.plan(repo, state)[0]["checkout"])
    output = state / "weights.json"
    assert main(["learn", "--train", str(output), *args]) == 1 and not output.exists()
    rows = corpus()
    persist(location, dict(schema=learning.SCHEMA, rows=rows))
    assert main(["learn", "--train", str(output), "--json", *args]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["training"] == 16 and report["holdout"]["examples"] == 4
    raw = output.read_bytes()
    assert json.loads(raw)["examples"] == 16
    assert main(["learn", "--train", str(output), *args]) == 1
    assert output.read_bytes() == raw
    with pytest.raises(ValueError, match="another checkout"):
        predictor.read(output, "other")
    assert main(["agent", "--json", *args]) == 0
    baseline = json.loads(capsys.readouterr().out)
    assert main(["agent", "--json", "--predict", str(output), *args]) == 0
    advisory = json.loads(capsys.readouterr().out)
    assert 0 <= advisory["ready"][0].pop("failure_estimate") <= 1
    assert advisory == baseline
    assert main(["agent", "--apply", "--predict", str(output), *args]) == 2
    assert tasks.plan(repo, state)[0]["status"] == "failed"
    assert learning.samples(location) == rows


def test_model_validation_and_reference_scope(example):
    repo, state, _, _ = example
    row = tasks.plan(repo, state)[0]
    model = predictor.fit(corpus(), predictor.REFERENCE)
    choices = [dict(name=row["name"])]
    predictor.annotate(model, [row], choices)
    assert choices[0]["failure_estimate"] is None
    predictor.annotate(model, [dict(row, runner="ruff")], choices)
    assert choices[0]["failure_estimate"] is not None
    path = repo / "bad.json"
    for bad in [dict(features=[]), dict(weights=[float("nan")] * 7), dict(weights=[1])]:
        path.write_text(json.dumps(model | bad))
        with pytest.raises(ValueError):
            predictor.read(path, row["checkout"])


def test_holdout_cannot_supply_missing_training_class(example):
    repo, state, _, args = example
    location = learning.path(state, tasks.plan(repo, state)[0]["checkout"])
    rows = corpus()
    persist(location, dict(schema=learning.SCHEMA, rows=[rows[0]] * 16 + [rows[1]] * 4))
    output = state / "model.json"
    assert main(["learn", "--train", str(output), *args]) == 1
    assert not output.exists()
