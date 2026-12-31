import os
import subprocess
import sys
from pathlib import Path

import pytest

from somna import api_probe
from somna.cli import main
from somna.dependencies import Scan
from somna.models import offline

LOG = "AttributeError: module 'widget' has no attribute 'render'"
YES = "def render(): return 1\n"
NO = "def legacy(): return 0\n"


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "profile")
    lib = "Lib" if os.name == "nt" else "lib/python3.11"
    site = tmp_path / ".venv" / lib / "site-packages"
    site.mkdir(parents=True)
    Path(".venv/pyvenv.cfg").write_text("version = 3.11.9")
    Path("pyproject.toml").write_text("[project]\ndependencies=[]\n")
    Path("widget.py").write_text(YES)
    (site / "widget.py").write_text(NO)
    Path("failure.log").write_text(LOG)
    return site / "widget.py"


def check(log=LOG):
    return api_probe.probe(Path.cwd(), Scan(python="3.11.9"), log, enabled=True)


def test_recheck_and_stale_history(project, monkeypatch, capsys):
    calls = []

    def suggest(prior, change, **kwargs):
        calls.append((prior, change))
        return offline.Advice("workspace", "ok")

    monkeypatch.setattr(offline, "choose", suggest)
    first = check()
    assert first.suspect == "installed" and len(first.checks) == 2
    assert "unconfirmed" in capsys.readouterr().out
    repeat = check()
    assert repeat.prior == "installed" and len(repeat.checks) == 1
    assert repeat.advice.status == "off"
    project.write_text(YES)
    Path("widget.py").write_text(NO)
    assert check().suspect == "workspace"
    assert calls == [("none", "unknown"), ("installed", "both")]


def test_gate_and_dependency_verdict(project, monkeypatch):
    monkeypatch.setattr(offline, "choose", lambda *a, **k: pytest.fail("model should be dormant"))
    Path("requirements.txt").write_text("widget>=2")
    for error in [LOG, "ModuleNotFoundError: No module named 'widget'", "AssertionError"]:
        Path("failure.log").write_text(error)
        assert main(["bot", "--local", "--log", "failure.log"]) == 1
    Path("widget.py").unlink()
    assert check().suspect == "installed"
    assert main(["bot", "--local"]) == 1


def test_unavailable_and_unverifiable(project):
    answer = check()
    assert answer.advice.status == "unavailable" and answer.suspect == "installed"
    for file in (project, Path("widget.py")):
        file.write_text("def __getattr__(k): return 1\n")
    assert not check().suspect
    assert check().advice.status == "off"
    project.write_text("raise RuntimeError('never execute')\n")
    assert not check().suspect


def test_race_and_scope(project, monkeypatch):
    def change(*args, **kwargs):
        project.write_text(NO + "# concurrent edit\n")
        return offline.Advice("workspace", "ok")

    monkeypatch.setattr(offline, "choose", change)
    assert not check().suspect
    monkeypatch.setattr(offline, "choose", lambda *a, **k: offline.Advice())
    assert check().prior == "none"
    assert check(LOG.replace("render", "other")).prior == "none"


def test_inference_contract(project, monkeypatch):
    runtime = Path.home() / ".somna/qwen-cpu"
    runtime.mkdir(parents=True)
    (runtime / ("llama-completion.exe" if os.name == "nt" else "llama-completion")).touch()
    (runtime / "qwen.gguf").touch()

    def fake(command, **kwargs):
        assert kwargs["timeout"] == 15 and kwargs["cwd"] == runtime
        assert "--offline" in command and "--grammar" in command
        assert "widget" not in command[-1] and "secret" not in command[-1]
        return subprocess.CompletedProcess(command, 0, b"workspace; run secret", b"")

    monkeypatch.setattr(subprocess, "run", fake)
    assert check(LOG + "\nsecret").advice.status == "rejected"

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("llama", 15)

    monkeypatch.setattr(subprocess, "run", timeout)
    assert offline.choose("none", "both").status == "failed or timed out"
    with pytest.raises(ValueError):
        offline.prompt("none", "both", caller="inject")
    assert "installed" in offline.prompt("installed", "both")


def test_real_cli_across_restarts(project):
    env = dict(os.environ, HOME=str(Path.home()), USERPROFILE=str(Path.home()))
    cmd = [sys.executable, "-I", "-m", "somna", "bot", "--log", "failure.log", "--local"]
    first = subprocess.check_output(cmd, text=True, env=env)
    assert "unavailable" in first and "Inspect installed" in first
    second = subprocess.check_output(cmd, text=True, env=env)
    assert "Model asleep" in second and "previous suspect: installed" in second
    assert "Inspect workspace" not in second
