"""Local learning never grants evidence or executes checks by itself."""

import json

import pytest

from somna import tasks
from somna.cli import main
from somna.models import learning, predictor, review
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


@pytest.mark.parametrize(
    ("log", "expected"),
    [
        ("E   subprocess.TimeoutExpired: cmd", "timeout"),
        ("ModuleNotFoundError: No module named 'private'", "dependency"),
        ("E   AssertionError: expected a TimeoutError", "assertion"),
        ("ConnectionRefusedError: x\nAssertionError: y", "mixed"),
        ("def test_TimeoutError(): pass", "unknown"),
        ("PermissionError: denied", "permission"),
    ],
)
def test_clues_are_bounded(log, expected):
    assert review.clue(dict(output=log)) == expected
    assert review.clue(dict(output=log + "x" * 5000)) == "unknown"


def test_review_edit_and_same_input_recovery(example, capsys):
    repo, state, test, args = example
    test.write_text(
        "import unittest, pathlib\nclass T(unittest.TestCase):\n"
        " def test_value(self): self.assertTrue(pathlib.Path('service').exists())\n"
    )
    assert main(["agent", "--apply", "--collect", "--json", *args]) == 2
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    entry = next(e["review"] for e in events if e["event"] == "result")
    assert entry["clue"] == "assertion" and entry["cause"] == "unknown"
    assert set(entry) == {"id", "clue", "cause", "followup"}
    before = tasks.plan(repo, state)[0]
    location = learning.path(state, before["checkout"])
    original = location.read_bytes()
    assert main(["learn", "--label", "bad", "environment", *args]) == 1
    assert main(["learn", "--label", entry["id"], "pass", *args]) == 1
    assert location.read_bytes() == original
    assert main(["learn", "--label", entry["id"], "environment", *args]) == 0
    assert tasks.plan(repo, state)[0]["status"] == "failed"
    (repo / "service").touch()
    capsys.readouterr()
    assert main(["run", "--all", "--collect", "--json", *args]) == 0
    retry = json.loads(capsys.readouterr().out)[0]["review"]
    assert retry == dict(entry, cause="environment", followup="passed")
    assert main(["learn", "--label", entry["id"], "unknown", *args]) == 0
    rows, cases = learning.history(location)
    assert [r[-1] for r in rows] == [1, 0] and cases[0]["cause"] == "unknown"


def test_legacy_unknown_and_retention(example, monkeypatch, capsys):
    repo, state, _, args = example
    location = learning.path(state, tasks.plan(repo, state)[0]["checkout"])
    persist(location, dict(schema=learning.SCHEMA, rows=corpus()[:2]))
    original = location.read_bytes()
    assert main(["learn", "--json", *args]) == 0
    old = json.loads(capsys.readouterr().out)["reviews"][0]
    assert old["clue"] == "legacy" and old["cause"] == "unknown"
    assert location.read_bytes() == original
    monkeypatch.setattr(learning, "LIMIT", 2)
    assert main(["run", "--all", "--collect", *args]) == 2
    rows, cases = learning.history(location)
    assert cases[0]["id"] == old["id"]
    assert main(["run", "--all", "--collect", *args]) == 2
    rows, cases = learning.history(location)
    assert cases[0]["followup"] == "failed" and cases[1]["cause"] == "unknown"
    assert main(["learn", "--label", old["id"], "regression", *args]) == 1


def test_corrupt_review_cannot_label_a_pass(example):
    repo, state, _, args = example
    location = learning.path(state, tasks.plan(repo, state)[0]["checkout"])
    item = review.case("1234567890", "syntax")
    persist(location, dict(schema=learning.REVIEWED, rows=corpus()[:1], cases=[item]))
    assert main(["learn", *args]) == 1


def test_similar_clues_count_distinct_nonconflicting_reviews():
    def labeled(key, cause):
        return dict(review.case("1234567890", "dependency", key), cause=cause)

    current = labeled("now", "unknown")
    history = [
        None,
        labeled("a", "environment"),
        labeled("a", "environment"),
        labeled("b", "regression"),
        labeled("b", "environment"),
        labeled("now", "regression"),
        labeled("c", "flaky"),
        labeled("d", "unknown"),
    ]
    info = review.public(current, history)
    assert info["similar"] == {"regression": 0, "environment": 1, "flaky": 1}
    assert info["cause"] == "unknown" and "match" not in info
    assert "similar" not in review.public(dict(current, clue="mixed"), history)


@pytest.mark.parametrize("restore", [True, False])
def test_restoration_requires_the_earlier_passing_inputs(example, restore, capsys):
    _, _, test, args = example
    broken = test.read_text()
    fixed = broken.replace("self.fail('secret')", "pass")
    command = ["run", "--all", "--collect", "--json", *args]
    test.write_text(fixed)
    assert main(command) == 0
    test.write_text(broken)
    assert main(command) == 2
    capsys.readouterr()
    test.write_text(fixed if restore else fixed + "# different edit\n")
    assert main(command) == 0
    result = json.loads(capsys.readouterr().out)[0]
    assert "previous_result" not in result
    if restore:
        assert result["review"]["followup"] == "restored_pass"
        assert result["review"]["cause"] == "unknown"
    else:
        assert "review" not in result


def test_regression_filter_keeps_original_split_and_drops_duplicates():
    cases = [None] + [
        dict(review.case("1234567890", "assertion", "f" * 64), cause=k)
        for k in (*review.CAUSES, "regression")
    ]
    rows = [[i, int(bool(c))] for i, c in enumerate(cases)]
    assert learning.regression_split(rows, cases, 3) == ([[0, 0], [1, 1]], [])


def test_reviewed_training_and_prediction(example, capsys):
    repo, state, _, args = example
    location = learning.path(state, tasks.plan(repo, state)[0]["checkout"])
    out = state / "reviewed.json"
    rows = corpus() * 2
    cases = [
        dict(review.case(f"{i:010x}", "assertion", f"{i:064x}"), cause="environment")
        if r[-1]
        else None
        for i, r in enumerate(rows)
    ]
    persist(location, dict(schema=learning.REVIEWED, rows=rows, cases=cases))
    assert main(["learn", "--train-regressions", str(out), *args]) == 1
    assert not out.exists()
    for i in [1, 3, 33]:
        assert main(["learn", "--label", cases[i]["id"], "regression", *args]) == 0
    capsys.readouterr()
    assert main(["learn", "--train-regressions", str(out), "--json", *args]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["training"] == 18 and result["excluded"] == 17
    assert result["holdout"]["examples"] == 5
    assert set(result["holdout"]["brier"]) == {"model", "prevalence"}
    assert main(["agent", "--predict", str(out), "--json", *args]) == 0
    estimate = json.loads(capsys.readouterr().out)["ready"][0]
    assert "regression_estimate" in estimate and "failure_estimate" not in estimate
    assert tasks.plan(repo, state)[0]["status"] == "new"
