import os
import subprocess
import sys
from pathlib import Path

import pytest

from somna import resolutions
from somna.intercept import Failure


@pytest.fixture
def project(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    root = tmp_path / "project"
    root.mkdir()
    return root


def run(root, *argv):
    home = str(Path.home())
    return subprocess.run(
        [sys.executable, "-I", "-m", "somna", "bot", "--", sys.executable, "-B", *argv],
        cwd=root,
        capture_output=True,
        text=True,
        env=dict(os.environ, HOME=home, USERPROFILE=home),
        timeout=30,
        check=False,
    )


def test_remembers_source_after_real_retry(project):
    script = project / "app.py"
    original = "print('PRIVATE_LOG')\nprint(1/0)\n"
    script.write_text(original)
    argv = ["app.py", "PRIVATE_ARG"]
    first = run(project, *argv)
    assert first.returncode == 1 and "divisor" in first.stderr
    script.write_text("print(42)\n")
    unrelated = run(project, "app.py")
    assert "retry passed" not in unrelated.stderr
    passed = run(project, *argv)
    assert passed.returncode == 0 and passed.stdout.strip() == "42"
    assert "caller changed" in passed.stderr and "Cause unconfirmed" in passed.stderr
    assert "retry passed" not in run(project, *argv).stderr
    script.write_text(original)
    again = run(project, *argv)
    assert "Prior recovery" in again.stderr and "divisor" in again.stderr
    data = (Path.home() / ".somna/retries.sqlite3").read_bytes()
    assert b"PRIVATE_LOG" not in data and b"PRIVATE_ARG" not in data


def test_tracks_missing_module_without_claiming_repair(project):
    (project / "app.py").write_text("import somna_example_widget\n")
    assert run(project, "app.py").returncode == 1
    (project / "somna_example_widget.py").write_text("available=True\n")
    result = run(project, "app.py")
    assert result.returncode == 0 and "workspace module appeared" in result.stderr


def test_changed_symptom_and_unchanged_retry(project, capsys):
    argv = ["some-command"]
    one, two = Failure("ValueError"), Failure("KeyError")

    def submit(failure):
        resolutions.finish(resolutions.begin(project, argv), project, failure)

    submit(one)
    submit(two)
    assert "remains unverified" in capsys.readouterr().out
    submit(None)
    assert "no tracked change" in capsys.readouterr().out
    submit(one)
    assert "Prior pass" not in capsys.readouterr().out
    submit(two)
    assert "Prior pass" in capsys.readouterr().out


def test_concurrent_finishes_do_not_link_wrong_retry(project, capsys):
    ticket = resolutions.begin(project, ["cmd"])
    resolutions.finish(ticket, project, Failure("KeyError"))
    resolutions.finish(ticket, project, Failure("TypeError"))
    assert "overlapping" in capsys.readouterr().out


def test_damaged_database_does_not_block_user_command(project):
    path = Path.home() / ".somna"
    path.mkdir()
    (path / "retries.sqlite3").write_bytes(b"broken" * 100)
    result = run(project, "-c", "raise SystemExit(29)")
    assert result.returncode == 29 and "memory unavailable" in result.stderr


def test_unavailable_memory_still_investigates(project):
    (Path.home() / ".somna").write_text("blocked")
    lib = "Lib" if os.name == "nt" else "lib/python3.11"
    (project / ".venv" / lib / "site-packages").mkdir(parents=True)
    (project / ".venv/pyvenv.cfg").write_text("version = 3.11.9")
    (project / "app.py").write_text("import somna_widget\nsomna_widget.render()\n")
    (project / "somna_widget.py").write_text("value = 1\n")
    result = run(project, "app.py")
    assert result.returncode == 1 and "Inspect workspace: no static definition" in result.stderr
