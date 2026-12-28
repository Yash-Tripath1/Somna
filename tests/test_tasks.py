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


@pytest.mark.parametrize("deps", ['["missing"]', '["unit"]', '["unit","unit"]', '"unit"', "[1]"])
def test_invalid_dependencies(project, deps):
    (project / "somna.toml").write_text(SPEC + "depends_on=" + deps)
    with pytest.raises(ValueError):
        tasks.config(project)


def test_replacement_checkout_cannot_inherit_pass(project, tmp_path):
    test = project / "tests/test_unit.py"
    test.write_text(
        "from pathlib import Path\nimport unittest\nclass Example(unittest.TestCase):\n"
        " def test_value(self): self.assertEqual(Path('local.txt').read_text(), 'first')\n"
    )
    (project / "local.txt").write_text("first")
    assert tasks.run_one(project, tmp_path, "unit")["status"] == "passed"
    prior = tasks.plan(project, tmp_path)[0]
    old = project.rename(tmp_path / "previous")
    project.mkdir()
    git(project, "init", "--template=", "-q", "-b", "main")
    (project / "tests").mkdir()
    for path in ("tests/test_unit.py", "somna.toml", "app.py"):
        (project / path).write_bytes((old / path).read_bytes())
    (project / "local.txt").write_text("second")
    row = tasks.plan(project, tmp_path)[0]
    assert row["status"] == "new" and row["reset_reason"] == "checkout changed"
    assert row["fingerprint"] != prior["fingerprint"] and row["recent_checks"] == 0
    with pytest.raises(ValueError, match="checkout changed"):
        tasks.run_one(project, tmp_path, "unit", row=prior)
    result = tasks.run_one(project, tmp_path, "unit")
    assert result["ran"] and result["status"] == "failed"


def test_git_marker_replacement(project, tmp_path):
    assert tasks.run_one(project, tmp_path, "unit")["status"] == "passed"
    (project / ".git").rename(tmp_path / "previous.git")
    git(project, "init", "--template=", "-q", "-b", "main")
    assert tasks.plan(project, tmp_path)[0]["reset_reason"] == "checkout changed"


@pytest.mark.parametrize("names", ['"MODE"', "[1]", '["BAD=VALUE"]', '["MODE","MODE"]'])
def test_invalid_environment_input(project, names):
    (project / "somna.toml").write_text(SPEC + "env_inputs=" + names)
    with pytest.raises(ValueError, match="env_inputs"):
        tasks.config(project)


def test_environment_changes(project, tmp_path, monkeypatch):
    name = "SOMNA_TEST_CONTEXT"
    monkeypatch.delenv(name, raising=False)
    (project / "somna.toml").write_text(SPEC + 'env_inputs=["SOMNA_TEST_CONTEXT"]')
    assert tasks.run_one(project, tmp_path, "unit")["status"] == "passed"
    before = tasks.plan(project, tmp_path)[0]
    monkeypatch.setenv("UNRELATED", "abc")
    assert not tasks.run_one(project, tmp_path, "unit")["ran"]
    monkeypatch.setenv(name, "")
    empty = tasks.plan(project, tmp_path)[0]
    assert empty["status"] == "stale" and empty["environment_changed"]
    with pytest.raises(ValueError, match="environment changed"):
        tasks.run_one(project, tmp_path, "unit", row=before)
    monkeypatch.setenv(name, "context-value-621")
    row = tasks.plan(project, tmp_path)[0]
    assert row["fingerprint"] != empty["fingerprint"] and row["cost_samples"] == 0
    result = tasks.run_one(project, tmp_path, "unit")
    assert result["ran"] and "env_key" not in result
    assert "context-value-621" not in json.dumps(result)
    assert "context-value-621" not in next(tmp_path.glob("task-*.json")).read_text()
    assert tasks.plan(project, tmp_path)[0]["status"] == "passed"


def test_cycle(project):
    (project / "somna.toml").write_text(
        SPEC + 'depends_on=["b"]\n' + SPEC.replace(".unit", ".b") + 'depends_on=["unit"]'
    )
    with pytest.raises(ValueError, match="unit -> b -> unit"):
        tasks.plan(project)


def test_diamond(project, tmp_path, capsys):
    # A single shared prerequisite, two children, one grandchild, one independent task.
    (project / "other").mkdir()
    (project / "other/test_other.py").write_text(
        "import unittest\nclass Other(unittest.TestCase):\n def test_other(self): pass\n"
    )

    def spec(name, *deps):
        return f'[responsibilities.{name}]\nrunner="unittest"\ntargets=["tests"]\ndepends_on={json.dumps(deps)}\n'

    (project / "somna.toml").write_text(
        spec("end", "left", "right")
        + spec("left", "unit")
        + spec("right", "unit")
        + spec("independent").replace('["tests"]', '["other"]')
        + SPEC
    )

    def call(*args):
        rc = main([*args, "--repo", str(project), "--state-dir", str(tmp_path), "--json"])
        return rc, {row["name"]: row for row in json.loads(capsys.readouterr().out)}

    rc, rows = call("run", "end", "--force")
    assert rc == 2 and list(rows) == ["end"] and not rows["end"]["ran"]
    rc, rows = call("run", "--all")
    assert rc == 0 and list(rows) == ["unit", "left", "right", "end", "independent"]
    assert all(r["ran"] for r in rows.values())
    (project / "app.py").write_text("X=42 # same answer, different input")
    rc, rows = call("plan")
    assert rows["unit"]["status"] == "stale"
    assert rows["independent"]["status"] == "passed"
    assert rows["left"]["waiting_for"] == {"unit": "stale"}
    assert rows["end"]["changed_dependencies"] == ["left", "right"]
    assert rows["end"]["waiting_for"] == {"left": "blocked", "right": "blocked"}
    rc, rows = call("run", "end", "--with-deps")
    assert rc == 0 and list(rows) == ["unit", "left", "right", "end"]
    assert all(r["ran"] for r in rows.values())
    (project / "app.py").write_text("X=17")
    rc, rows = call("run", "end", "--with-deps")
    assert rc == 2 and rows["unit"]["status"] == "failed"
    assert [k for k, v in rows.items() if v["ran"]] == ["unit"]
    assert rows["end"]["status"] == "blocked"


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
        'discovery = "unknown"',
        'extra = "unknown"',
    ],
)
def test_reject_config(project, bad):
    config = SPEC.splitlines()
    config = [line for line in config if not line.startswith(bad.split()[0])]
    (project / "somna.toml").write_text("\n".join([*config, bad]))
    with pytest.raises(ValueError):
        tasks.config(project)


def test_discovery_and_removal(project, tmp_path):
    (project / "somna.toml").write_text(SPEC.replace('inputs = ["app.py"]', ""))
    (project / "other.py").write_text("X=1")
    first = tasks.run_one(project, tmp_path, "unit")
    assert first["discovered"] == ["app.py"] and first["status"] == "passed"
    (project / "other.py").write_text("X=2")
    assert not tasks.run_one(project, tmp_path, "unit")["ran"]
    (project / "app.py").write_text("X=17")
    assert tasks.run_one(project, tmp_path, "unit")["status"] == "failed"
    (project / "app.py").unlink()
    assert tasks.plan(project, tmp_path)[0]["changed"] == ["app.py"]


def test_package_cycle_and_conftest(project, tmp_path):
    pkg = project / "src/pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("raise RuntimeError('never import')")
    (pkg / "a.py").write_text("from . import b")
    (pkg / "b.py").write_text("from .a import value")
    (project / "conftest.py").write_text("import app")
    (project / "tests/test_unit.py").write_text("import pkg.a as subject")
    (project / "somna.toml").write_text(
        '[responsibilities.unit]\nrunner="pytest"\ntargets=["tests/test_unit.py"]'
    )

    def plan():
        return tasks.plan(project, tmp_path)[0]

    before = plan()
    assert before["discovered"] == [
        "app.py",
        "conftest.py",
        "src/pkg/__init__.py",
        "src/pkg/a.py",
        "src/pkg/b.py",
    ]
    (pkg / "b.py").write_text("value = 1")
    assert plan()["fingerprint"] != before["fingerprint"]


@pytest.mark.parametrize(
    "source",
    [
        "import importlib; importlib.import_module(name)",
        "x = (",
        "__import__('app')",
        "pytest_plugins = ['helpers']",
    ],
)
def test_fallback(project, tmp_path, source):
    (project / "tests/test_unit.py").write_text(source)
    extra = project / "extra.py"
    extra.write_text("X=42")
    row = tasks.plan(project, tmp_path)[0]
    assert row["fallback"] and "extra.py" in row["discovered"]
    extra.write_text("X=17")
    assert tasks.plan(project, tmp_path)[0]["fingerprint"] != row["fingerprint"]


def test_shadow_catches_undeclared_input_and_revokes_pass(project, tmp_path, capsys):
    (project / "somna.toml").write_text(SPEC.replace('inputs = ["app.py"]', 'discovery = "manual"'))

    def run(code):
        assert (
            main(["shadow", "--repo", str(project), "--state-dir", str(tmp_path), "--json"]) == code
        )
        return json.loads(capsys.readouterr().out)

    first = run(0)
    assert first["selected"]["tasks"]["unit"]["ran"]
    assert first["full"]["tasks"]["unit"]["ran"]
    assert "output" not in first["full"]["tasks"]["unit"]
    (project / "app.py").write_text("X = 17")
    report = run(2)
    assert report["missed"] == ["unit"] and not report["incomplete"]
    assert not report["selected"]["tasks"]["unit"]["ran"]
    assert tasks.plan(project, tmp_path)[0]["status"] == "failed"
    assert run(2)["selected"]["tasks"]["unit"]["ran"]


def test_shadow_blocked(project, tmp_path, capsys):
    (project / "app.py").unlink()
    assert main(["shadow", "--repo", str(project), "--state-dir", str(tmp_path), "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["incomplete"] == ["unit"] and report["saved_seconds"] is None


def test_shadow_drift_and_disagreement():
    from somna.shadow import compare

    def arm(status, elapsed):
        return {
            "seconds": elapsed,
            "tasks": {"unit": {"ran": True, "status": status, "fingerprint": "a"}},
        }

    selected, full = arm("failed", 2), arm("passed", 1)
    report = compare(selected, full, {"unit": "a"})
    assert report["disagreements"] == ["unit"] and report["saved_seconds"] == -1
    assert compare(selected, full, {"unit": "b"})["incomplete"] == ["unit"]


def test_audit_budget_and_hidden_failure(project, tmp_path, capsys):
    (project / "somna.toml").write_text(SPEC.replace('inputs = ["app.py"]', 'discovery = "manual"'))

    def call(rc, *args):
        assert main([*args, "--repo", str(project), "--state-dir", str(tmp_path), "--json"]) == rc
        return json.loads(capsys.readouterr().out)

    first = call(0, "run", "unit", "--audit-budget", "0")[0]
    assert first["decision"] == "required" and first["cost_seconds"] > 0
    plan = call(0, "plan", "--audit-budget", "60")[0]
    assert plan["decision"] == "audit" and plan["estimate_seconds"] == first["cost_seconds"]
    (project / "app.py").write_text("X=13")
    assert not call(0, "run", "unit", "--audit-budget", "0")[0]["ran"]
    audit = call(2, "shadow", "--audit-budget", "60")
    assert audit["selected"]["tasks"]["unit"]["decision"] == "audit"
    assert audit["selected"]["tasks"]["unit"]["status"] == "failed"
    assert not audit["missed"] and audit["audit_seconds"] > 0
    assert call(2, "plan")[0]["cost_samples"] == 1
    (project / "app.py").write_text("X=42")
    repair = call(0, "run", "unit", "--audit-budget", "0")[0]
    assert repair["decision"] == "required" and repair["ran"]
    (project / "somna.toml").write_text(SPEC)
    assert call(2, "plan")[0]["estimate_seconds"] is None


def test_audit_failure_blocks_dependent(project, tmp_path, capsys, monkeypatch):
    test = project / "tests/test_unit.py"
    test.write_text(
        "import os\n"
        + test.read_text().replace("app.X,42", 'app.X,int(os.getenv("SOMNA_EXPECTED_VALUE", "42"))')
    )
    (project / "somna.toml").write_text(
        SPEC + '[responsibilities.child]\nrunner="unittest"\ntargets=["tests"]\ndepends_on=["unit"]'
    )
    opts = ["--repo", str(project), "--state-dir", str(tmp_path), "--json"]
    assert main(["run", "--all", *opts]) == 0
    capsys.readouterr()
    monkeypatch.setenv("SOMNA_EXPECTED_VALUE", "0")
    assert main(["run", "--all", "--audit-budget", "60", *opts]) == 2
    parent, child = json.loads(capsys.readouterr().out)
    assert parent["decision"] == "audit" and parent["status"] == "failed"
    assert child["decision"] == "blocked" and not child["ran"]
    with pytest.raises(SystemExit):
        main(["run", "--all", "--force", "--audit-budget", "1", *opts])


def test_risk_history_and_policy(project, tmp_path, capsys):
    opts = ["--repo", str(project), "--state-dir", str(tmp_path), "--json"]

    def invoke(code, *args):
        assert main([*args, *opts]) == code
        return json.loads(capsys.readouterr().out)

    (project / "app.py").write_text("X=0")
    invoke(2, "run", "unit")
    (project / "app.py").write_text("X=42")
    invoke(0, "run", "unit")
    risk = ["--audit-budget", "60", "--audit-policy", "risk"]
    row = invoke(0, "plan", *risk)[0]
    assert (row["recent_failures"], row["recent_checks"]) == (1, 2)
    assert row["decision"] == "audit" and row["risk_score"] > 0 and "outcomes" not in row
    assert invoke(0, "plan", "--audit-budget", "60")[0]["audit_policy"] == "oldest"
    assert invoke(0, "run", "unit")[0]["ran"] is False
    report = invoke(0, "shadow", *risk)
    assert (
        report["audit_policy"] == "risk"
        and report["selected"]["tasks"]["unit"]["recent_checks"] == 2
    )
    assert invoke(0, "plan", *risk)[0]["recent_checks"] == 4
    (project / "somna.toml").write_text(SPEC.replace("30", "35"))
    assert invoke(2, "plan", *risk)[0]["recent_checks"] == 0
    assert main(["run", "unit", "--audit-policy", "risk", *opts]) == 1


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
