import json
import subprocess
from types import SimpleNamespace

import pytest

from somna import tasks
from somna.cli import main
from somna.sources import git

SPEC = """[responsibilities.unit]
runner = "unittest"
targets = ["tests"]
inputs = ["app.py"]
timeout = 30
"""


@pytest.fixture
def project(tmp_path):
    p = tmp_path / "repo"
    p.mkdir()
    git(p, "init", "--template=", "--object-format=sha1", "-q", "-b", "main")
    (p / "tests").mkdir()
    (p / "app.py").write_text("X = 42")
    (p / "somna.toml").write_text(SPEC)
    (p / "tests/test_unit.py").write_text(
        "import unittest, app\nclass Example(unittest.TestCase):\n def test_value(self): self.assertEqual(app.X,42)\n"
    )
    return p


def test_real_unittest(project, tmp_path, capsys):
    def call(*args):
        code = main([*args, "--repo", str(project), "--state-dir", str(tmp_path), "--json"])
        return code, json.loads(capsys.readouterr().out)[0]

    assert call("plan")[1]["status"] == "new"
    code, item = call("run", "unit")
    assert code == 0 and item["ran"] and item["exit_code"] == 0
    (project / "unrelated.md").write_text("note")
    assert not call("run", "--all")[1]["ran"]
    assert call("run", "unit", "--force")[1]["ran"]
    (project / "app.py").write_text("X = 12345")
    item = call("plan")[1]
    assert item["status"] == "stale" and item["changed"] == ["app.py"]
    code, item = call("run", "unit")
    assert code == 2 and item["status"] == "failed" and "AssertionError" in item["output"]
    assert call("run", "unit")[1]["ran"]
    (project / "app.py").unlink()
    code, item = call("run", "unit")
    assert code == 2 and not item["ran"] and item["blocked"] == ["app.py"]


def test_definition_and_timeout(project, tmp_path, monkeypatch):
    assert tasks.run_one(project, tmp_path, "unit")["status"] == "passed"
    (project / "somna.toml").write_text(SPEC.replace("30", "1"))
    assert tasks.plan(project, tmp_path)[0]["status"] == "stale"
    original = subprocess.run

    def fake(argv, **kwargs):
        if "unittest" in argv:
            raise subprocess.TimeoutExpired(argv, 1)
        return original(argv, **kwargs)

    monkeypatch.setattr(subprocess, "run", fake)
    assert tasks.run_one(project, tmp_path, "unit")["status"] == "timeout"
    assert tasks.plan(project, tmp_path)[0]["status"] == "timeout"


def test_mutation_during_check(project, tmp_path, monkeypatch):
    original = subprocess.run

    def fake(argv, **kwargs):
        if "unittest" in argv:
            (project / "app.py").write_text("X = 67")
            return SimpleNamespace(returncode=0)
        return original(argv, **kwargs)

    monkeypatch.setattr(subprocess, "run", fake)
    assert tasks.run_one(project, tmp_path, "unit")["status"] == "unstable"
    assert tasks.plan(project, tmp_path)[0]["status"] == "stale"


@pytest.mark.parametrize(
    "bad",
    [
        'runner = "shell"',
        'targets = ["../tests"]',
        'targets = ["--help"]',
        "timeout = true",
        'extra = "unknown"',
    ],
)
def test_reject_config(project, bad):
    config = SPEC.splitlines()
    config = [line for line in config if not line.startswith(bad.split()[0])]
    (project / "somna.toml").write_text("\n".join([*config, bad]))
    with pytest.raises(ValueError):
        tasks.config(project)


def test_plan_never_runs(project, tmp_path, monkeypatch):
    def forbidden(*args):
        pytest.fail("unexpected project execution")

    monkeypatch.setattr(tasks, "run_one", forbidden)
    opts = ["--repo", str(project), "--state-dir", str(tmp_path)]
    assert main(["run", *opts]) == 1
    assert main(["run", "unit", "--all", *opts]) == 1
    assert main(["plan", *opts]) == 2
    assert main(["run", "absent", *opts]) == 1


def test_empty_suite_is_not_a_pass(project, tmp_path):
    (project / "tests/test_unit.py").write_text("# no tests")
    row = tasks.run_one(project, tmp_path, "unit")
    assert row["exit_code"] == 0 and row["status"] == "unconfirmed"


def test_forced_run_interrupted(project, tmp_path, monkeypatch):
    assert tasks.run_one(project, tmp_path, "unit")["status"] == "passed"
    original = subprocess.run

    def interrupt(argv, **kwargs):
        if "unittest" in argv:
            raise KeyboardInterrupt
        return original(argv, **kwargs)

    monkeypatch.setattr(subprocess, "run", interrupt)
    with pytest.raises(KeyboardInterrupt):
        tasks.run_one(project, tmp_path, "unit", force=True)
    assert tasks.plan(project, tmp_path)[0]["status"] == "incomplete"
