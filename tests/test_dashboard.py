"""Drive the dashboard against real Git and unittest, without needing a physical console."""

import os
import time
from contextlib import nullcontext
from pathlib import Path
from queue import SimpleQueue

import pytest

from somna import dashboard
from somna.cli import main, parser
from somna.sources import git

UI = os.environ.get("SOMNA_TEST_UI")
native = pytest.mark.skipif(not UI, reason="set SOMNA_TEST_UI to the trusted Rust dashboard")


@pytest.fixture
def project(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "--template=", "--object-format=sha1", "-q", "-b", "main")
    git(
        repo,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.org",
        "commit",
        "--allow-empty",
        "-qm",
        "start",
    )
    (repo / "tests").mkdir()
    (repo / "tests/test_demo.py").write_text(
        "import unittest\nclass Demo(unittest.TestCase):\n def test_demo(self): self.fail('red marker')\n"
    )
    (repo / "somna.toml").write_text(
        '[responsibilities.unit]\nrunner="unittest"\ntargets=["tests"]\n'
    )
    return parser().parse_args(
        [
            "dashboard",
            "--repo",
            str(repo),
            "--state-dir",
            str(tmp_path / "state"),
            "--ui",
            UI or "fake",
        ]
    )


def test_explains_edit_and_restoration(project):
    path = project.repo / "tests/test_demo.py"
    path.write_text("import unittest\nclass Demo(unittest.TestCase):\n def test_ok(self): pass\n")
    original = path.read_bytes()
    spec = project.repo / "somna.toml"
    spec.write_text(
        spec.read_text() + spec.read_text().replace(".unit]", ".suite]") + 'depends_on=["unit"]\n'
    )
    events = SimpleQueue()
    project.allow_run = True
    previous = dashboard.update(project, "", {}, events)
    verified = dashboard.update(project, "*", previous, events)
    path.write_bytes(original + b"# comment only\n")
    changed = dashboard.update(project, "", {}, events)["responsibilities"]
    assert [r["status"] for r in changed] == ["stale", "blocked"]
    lines = list(dashboard.details(changed[0]))
    assert lines[0] == "1 input changed" and "different inputs" in lines[1]
    assert "~ tests/test_demo.py" in lines
    assert "Needs a pass from unit" in dashboard.explanation(changed[1])
    path.write_bytes(original)
    restored = dashboard.update(project, "", {}, events)
    assert [r["status"] for r in restored["responsibilities"]] == ["passed", "passed"]
    assert [r["last"] for r in restored["responsibilities"]] == [
        r["last"] for r in verified["responsibilities"]
    ]
    assert "No rerun needed" in dashboard.explanation(restored["responsibilities"][0])


def test_escape_frame():
    value = dashboard.field("foo\nrun *\t\x1b[2J\x1e\x7f\u202e")
    assert value.isascii() and value.isprintable()
    assert len(dashboard.field("x" * 2000)) <= 1024


def test_reject_project_binary(project):
    project.ui = Path("somna-ui")
    with pytest.raises(ValueError, match="absolute"):
        dashboard.execute(project)


def test_no_execution_or_changed_confirmation(project):
    events = SimpleQueue()
    previous = dashboard.update(project, "", {}, events)
    assert previous["responsibilities"][0]["status"] == "new"
    with pytest.raises(ValueError, match="disabled"):
        dashboard.run_checks(project, "unit", previous, events)
    project.allow_run = True
    (project.repo / "tests/test_demo.py").write_text("raise RuntimeError")
    with pytest.raises(ValueError, match="Inputs changed"):
        dashboard.run_checks(project, "unit", previous, events)
    assert not list(project.state_dir.glob("task-*.json"))


def test_all_runs_dependencies_then_reuses(project):
    (project.repo / "tests/test_demo.py").write_text(
        "import unittest\nclass Demo(unittest.TestCase):\n def test_ok(self): pass\n"
    )
    spec = project.repo / "somna.toml"
    spec.write_text(
        spec.read_text() + spec.read_text().replace(".unit]", ".suite]") + 'depends_on=["unit"]\n'
    )
    events = SimpleQueue()
    project.allow_run = True
    first = dashboard.update(project, "", {}, events)
    after = dashboard.update(project, "suite", first, events)
    assert [row["status"] for row in after["responsibilities"]] == ["passed", "passed"]
    events = SimpleQueue()
    dashboard.run_checks(project, "*", after, events)
    for name in ("unit", "suite"):
        assert events.get_nowait() == ("busy", name)
        kind, line = events.get_nowait()
        assert kind == "log" and line.startswith(f"log\t{name}\treused\t")


@native
def test_once_and_error(project, capsys, monkeypatch):
    monkeypatch.setenv("COLUMNS", "100")
    monkeypatch.setenv("LINES", "24")
    args = [
        "dashboard",
        "--once",
        "--repo",
        str(project.repo),
        "--state-dir",
        str(project.state_dir),
        "--ui",
        UI,
    ]
    assert main(args) == 0
    out = capsys.readouterr().out
    assert "unit" in out and "NEW" in out and "\033" not in out
    (project.repo / "somna.toml").write_text("not toml")
    assert main(args) == 2
    assert "ERROR" in capsys.readouterr().out
    assert not list(project.state_dir.glob("task-*.json"))


@native
def test_interactive_failure(project, monkeypatch):
    project.allow_run = True
    deadline = time.monotonic() + 15
    seen = []

    def show(ui, size, key, busy, allow, color, updates):
        action, lines = original(ui, (100, 36), key, busy, allow, False, updates)
        seen.append("\n".join(lines))
        return action, lines

    original = dashboard.draw

    def key():
        assert time.monotonic() < deadline
        if not seen:
            return ""
        if "y confirm" in seen[-1]:
            return "y"
        if "NEW" in seen[-1] and "LIVE" in seen[-1]:
            return "r"
        if "FAILED" in seen[-1] and "LIVE" in seen[-1]:
            return "q"
        return ""

    monkeypatch.setattr(dashboard, "terminal", lambda: nullcontext(key))
    monkeypatch.setattr(dashboard, "draw", show)
    assert dashboard.execute(project) == 0
    assert any("y confirm" in screen for screen in seen)
    assert "FAILED" in seen[-1] and "red marker" in seen[-1]
