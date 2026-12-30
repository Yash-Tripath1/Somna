import os
import subprocess
from pathlib import Path

import pytest

from somna import bot
from somna.cli import main
from somna.dependencies import scan_repo


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    site = tmp_path / ".venv" / ("Lib" if os.name == "nt" else "lib/python3.11") / "site-packages"
    site.mkdir(parents=True)
    (tmp_path / ".venv/pyvenv.cfg").write_text("version = 3.11.9\n")
    (tmp_path / "requirements.txt").write_text("widget>=1\n")
    return site


def package(site, name, version="1", headers=""):
    path = site / f"{name}-{version}.dist-info"
    path.mkdir()
    (path / "METADATA").write_text(f"Name: {name}\nVersion: {version}\n{headers}")


def test_graph_markers_extras_and_cycles(repo):
    package(repo, "widget", headers="Requires-Dist: child[cli]\n")
    package(
        repo,
        "child",
        headers="Provides-Extra: cli\nRequires-Dist: widget\n"
        "Requires-Dist: missing; extra == 'cli'\nRequires-Dist: future; python_version > '3.11'\n",
    )
    scan = scan_repo(Path.cwd())
    assert scan.issues == ["child needs missing, missing"]
    assert scan.checked == {"widget", "child", "missing"}
    package(repo, "missing")
    assert main(["bot"]) == 0


def test_version_and_dev(repo, capsys):
    package(repo, "widget", "0.1")
    Path("pyproject.toml").write_text(
        '[project]\nrequires-python=">=3.12"\ndependencies=[]\n[dependency-groups]\ndev=["tool"]'
    )
    assert main(["bot"]) == 1
    text = capsys.readouterr().out
    assert "found 0.1" in text and "needs Python" in text and "needs tool" not in text
    assert main(["bot", "--dev"]) == 1
    assert "needs tool" in capsys.readouterr().out


def test_unknown_inputs_are_not_green(repo, capsys):
    Path("requirements.txt").write_text("-r ../secret\n--index-url https://secret.invalid\n")
    assert main(["bot"]) == 2
    assert "secret" not in capsys.readouterr().out
    assert main(["bot", "--log", "../outside"]) == 2
    Path(".venv/pyvenv.cfg").unlink()
    assert main(["bot"]) == 2


def test_no_import_and_memory_changes_probes(repo, capsys):
    Path("failure.log").write_text("E ModuleNotFoundError: No module named 'widget'\n")
    Path("widget.py").write_text("raise RuntimeError('must never run')")
    args = ["bot", "--log", "failure.log"]
    assert main(args) == 1
    assert "Inspecting environment" in capsys.readouterr().out
    assert main(args) == 1
    second = capsys.readouterr().out
    assert "Inspecting source" in second and "Inspecting environment" not in second
    Path("widget.py").unlink()
    assert main(args) == 1
    assert "Contradiction" in capsys.readouterr().out


def test_model_is_optional_and_never_overrides_check(repo, monkeypatch, capsys):
    calls = []

    def suggest(alias, port, evidence):
        calls.append(evidence.labels)
        return {"error": "unavailable"}

    monkeypatch.setattr(bot.model, "suggest", suggest)
    args = ["bot", "--log", "failure.log", "--model", "local"]
    Path("failure.log").write_text("AssertionError")
    assert main(args) == 1
    assert not calls
    Path("failure.log").write_text("AssertionError: lengths differ. SECRET")
    assert main(args) == 1
    assert calls == [("assertion", "length_mismatch")]
    assert "SECRET" not in capsys.readouterr().out


def test_hooks_protect_existing_files(repo):
    subprocess.run(["git", "init", "-q"], check=True)
    hook = Path(".git/hooks/post-commit")
    hook.write_text("# preserve this")
    assert main(["bot", "--install"]) == 1
    assert not Path(".git/hooks/post-merge").exists()
    assert hook.read_text() == "# preserve this"
    hook.unlink()
    assert main(["bot", "--install"]) == 0
    assert "-I -m somna bot" in hook.read_text()
    assert main(["bot", "--install"]) == 0
    assert main(["bot", "--remove"]) == 0
    assert not hook.exists()
