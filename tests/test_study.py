import json

import pytest

from somna.cli import main
from somna.config import DEFAULT, validate_config
from somna.core import Decision, save
from somna.engine import Session
from somna.policies import REGISTRY
from somna.study import hashes, logical_hash, read_rows, validate


def test_policy_receives_only_routing_configuration(monkeypatch):
    class Probe:
        def __init__(self, name, config, seed):
            assert set(config) == {"period", "random_probability", "paths"}
            assert seed != 11
            with pytest.raises(TypeError):
                config["period"] = 1

        def decide(self, o, memory, budget):
            return Decision("skip", "probe")

    monkeypatch.setitem(REGISTRY, "probe", Probe)
    Session("probe", DEFAULT, 11, "t")


@pytest.mark.parametrize(
    "changes",
    [
        {"period": 0},
        {"random_probability": 2},
        {"seeds": [1, 1]},
        {"policies": ["bad"]},
        {"budget": {"unit": "check", "limit": -1}},
    ],
)
def test_config_errors(changes):
    with pytest.raises(ValueError):
        validate_config({**DEFAULT, **changes})


def test_cli_demo_and_report(tmp_path, capsys):
    base = tmp_path / "example"
    args = ["demo", "--out", str(base)]
    assert main(args) == 0
    assert main(args) == 1
    root = base / "pilot"
    assert main(["inspect", "--repo", str(base / "example-repo"), "--limit", "5"]) == 0
    assert main(["validate", str(root)]) == 0
    assert main(["report", str(root), "--out", str(tmp_path / "standalone.html")]) == 0
    assert (tmp_path / "standalone.html").read_bytes() == (root / "report.html").read_bytes()
    assert len(list((root / "figures").iterdir())) == 12
    assert "Validated" in capsys.readouterr().out
    (root / "metrics.csv").write_text("altered")
    with pytest.raises(ValueError, match="changed"):
        validate(root)


def test_replay_without_checker(tmp_path):
    from somna.sources import generate

    repo = tmp_path / "repo"
    generate(repo, 5, 3, 3)
    root = tmp_path / "out"
    assert main(["replay", "--repo", str(repo), "--policy", "always", "--out", str(root)]) == 0
    validate(root)
    summary = json.loads((root / "summary.json").read_text())[0]
    assert summary["runs"] == 3 and summary["checks"] == 0 and summary["recall"] is None
    assert not (root / "reference_outcomes.jsonl").read_bytes()


def test_semantic_validation_after_rehash(tmp_path):
    config = tmp_path / "run.yaml"
    config.write_text(
        "source: synthetic_git\nchecker: contract_consistency\ncommits: 3\nseeds: [5]\npolicies: [always]\n"
    )
    root = tmp_path / "run"
    assert main(["experiment", "run", str(config), "--out", str(root)]) == 0
    manifest = validate(root)
    path = root / "decisions.jsonl"
    rows = read_rows(path)
    rows[0]["settled"] = 0
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    manifest["hashes"] = hashes(root)
    manifest["logical_hash"] = logical_hash(
        read_rows(root / "events.jsonl"), rows, read_rows(root / "reference_outcomes.jsonl")
    )
    save(root / "manifest.json", manifest)
    with pytest.raises(ValueError, match="settled"):
        validate(root)
