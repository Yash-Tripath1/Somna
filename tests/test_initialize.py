"""Exercise both CLI entry points and generated checks in disposable repositories."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from somna import initialize, tasks, workspace
from somna.cli import main
from somna.sources import git


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "demo"
    root.mkdir()
    git(root, "init", "-q", "--template=", "-b", "main")
    (root / "tests").mkdir()
    (root / "tests/test_demo.py").write_text("raise RuntimeError('must not import')\n")
    return root


def init(repo, *args):
    return main(["init", "--repo", str(repo), *args])


def test_preview_then_create_and_preserve(repo, capsys):
    (repo / "src").mkdir()
    (repo / "src/package.py").touch()
    (repo / "uv.lock").touch()
    (repo / "pyproject.toml").write_text("[tool.ruff]\n")
    (repo / ".gitignore").write_text("private.py\n")
    (repo / "private.py").touch()
    (repo / "conftest.py").write_text("raise RuntimeError('never run hooks')")
    dest = repo / tasks.CONFIG
    assert init(repo / "src", "--dry-run", "--json") == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["status"] == "preview" and not dest.exists()
    assert init(repo, "--json") == 0
    assert json.loads(capsys.readouterr().out)["status"] == "created"
    assert dest.read_text() == preview["config"]
    specs = tasks.config(repo)
    assert specs["tests"]["inputs"] == ["conftest.py", "pyproject.toml", "src", "uv.lock"]
    assert specs["tests"]["network"] == "detect" and specs["tests"]["trace_reads"]
    assert specs["lint"]["targets"] == ["conftest.py", "src", "tests"]
    custom = dest.read_bytes() + b"# my changes\n"
    dest.write_bytes(custom)
    assert init(repo, "--json") == 0
    assert json.loads(capsys.readouterr().out)["status"] == "unchanged"
    assert init(repo, "--dry-run") == 0
    assert dest.read_bytes() == custom


def test_unittest_reuse_and_failure_after_change(repo, tmp_path):
    test = repo / "tests/test_demo.py"
    test.write_text(
        "import unittest, example\nclass T(unittest.TestCase):\n"
        " def test_answer(self): self.assertEqual(example.answer, 42)\n"
    )
    source = repo / "example.py"
    source.write_text("answer = 42\n")
    assert init(repo, "--runner", "unittest") == 0
    state = tmp_path / "state"
    first = tasks.run_one(repo, state, "tests")
    assert first["ran"] and first["status"] == "passed"
    assert not tasks.run_one(repo, state, "tests")["ran"]
    source.write_text("answer = 0\n")
    last = tasks.run_one(repo, state, "tests")
    assert last["ran"] and last["status"] == "failed"


def test_pytest_paths_and_explicit_override(repo):
    (repo / "qa").mkdir()
    (repo / "qa/spec.py").touch()
    (repo / "pyproject.toml").write_text('[tool.pytest.ini_options]\ntestpaths = ["qa"]')
    assert init(repo) == 0
    assert tasks.config(repo)["tests"]["targets"] == ["qa"]
    (repo / tasks.CONFIG).unlink()
    assert init(repo, "--tests", "tests/") == 0
    assert tasks.config(repo)["tests"]["targets"] == ["tests"]


def test_package_tests_and_root_modules(repo):
    (repo / "pkg/tests").mkdir(parents=True)
    (repo / "pkg/tests/thing_test.py").touch()
    (repo / "test_smoke.py").touch()
    assert init(repo) == 0
    assert tasks.config(repo)["tests"]["targets"] == ["pkg/tests", "test_smoke.py", "tests"]


def test_no_silent_lint_only(repo, capsys):
    (repo / "tests/test_demo.py").rename(repo / "tests/custom_tests.py")
    assert init(repo) == 1
    assert not (repo / tasks.CONFIG).exists()
    assert init(repo, "--ruff") == 0
    assert "Lint only" in capsys.readouterr().out
    assert list(tasks.config(repo)) == ["lint"]


@pytest.mark.parametrize(
    "bad", ["../outside", "tests/*", "/", "unknown", ".git", "tests/test_demo.py"]
)
def test_invalid_targets_leave_no_config(repo, bad):
    assert init(repo, "--tests", bad) == 1
    assert not (repo / tasks.CONFIG).exists()


def test_invalid_and_deleted_config(repo):
    dest = repo / tasks.CONFIG
    dest.write_text("not valid toml")
    assert init(repo) == 1
    assert dest.read_text() == "not valid toml"
    git(repo, "add", tasks.CONFIG)
    dest.unlink()
    assert init(repo) == 1
    assert not dest.exists()


def test_exclusive_creation(repo, monkeypatch):
    original = initialize.propose
    dest = repo / tasks.CONFIG

    def concurrent_write(*args):
        proposal = original(*args)
        dest.write_bytes(b"concurrent edit")
        return proposal

    monkeypatch.setattr(initialize, "propose", concurrent_write)
    assert init(repo) == 1
    assert dest.read_bytes() == b"concurrent edit"


def test_refuse_non_regular_file(repo):
    (repo / tasks.CONFIG).mkdir()
    assert init(repo) == 1
    assert (repo / tasks.CONFIG).is_dir()


def test_replaced_checkout(repo, monkeypatch):
    ids = iter([1, 2])
    monkeypatch.setattr(workspace, "checkout_identity", lambda _: next(ids))
    assert init(repo) == 1
    assert not (repo / tasks.CONFIG).exists()


def test_portable_without_site_packages(repo, tmp_path):
    builder = Path(__file__).resolve().parents[1] / "tools/portable.py"
    bundle = tmp_path / "somna.pyz"
    subprocess.run([sys.executable, builder, bundle], check=True)
    raw = subprocess.check_output(
        [sys.executable, "-I", "-S", bundle, "init", "--repo", repo, "--json"]
    )
    report = json.loads(raw)
    assert report["status"] == "created"
    assert any("Missing" in line and "pytest" in line for line in report["guidance"])
