import subprocess
import sys
from pathlib import Path

import pytest

from somna import intercept
from somna.cli import main


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    profile = tmp_path / "profile"
    profile.mkdir()
    monkeypatch.setattr(Path, "home", lambda: profile)
    monkeypatch.setenv("HOME", str(profile))
    monkeypatch.setenv("USERPROFILE", str(profile))
    return tmp_path


def wrapped(*args):
    return main(["bot", "--", sys.executable, "-I", *args])


def test_literal_argv_and_separate_output(repo, capsys):
    assert (
        wrapped(
            "-c",
            "import sys;print(sys.argv[1]);print('warning',file=sys.stderr)",
            "x; echo BAD > touched",
        )
        == 0
    )
    result = capsys.readouterr()
    assert result.out.strip() == "x; echo BAD > touched"
    assert result.err.strip() == "warning"
    assert not Path("touched").exists()


def test_reject_implicit_command_and_mixed_modes(repo):
    assert main(["bot", "python", "app.py"]) == 1
    assert main(["bot", "--install", "--", "other"]) == 1
    assert main(["bot", "--"]) == 1


def test_bounded_output_preserves_verdict(repo, capsys):
    code, log = intercept.capture(
        [
            sys.executable,
            "-c",
            "import sys;print('x'*200000);print('y'*200000,file=sys.stderr);sys.exit(13)",
        ]
    )
    assert code == 13 and len(log) <= 2 * intercept.LIMIT + 1
    assert len(capsys.readouterr().out) > 200000


def test_real_frame_and_read_only_git(repo, capsys):
    subprocess.run(["git", "init", "-q"], check=True)
    script = Path("app.py")
    script.write_text("print(1/0)\n")
    assert wrapped("app.py") == 1
    message = capsys.readouterr().err
    assert "app.py:1" in message and "divisor" in message
    assert script.read_text() == "print(1/0)\n"
    assert not (repo / ".git/index").exists()


def test_pytest_and_untrusted_paths(repo):
    Path("check.py").write_text("assert False")
    failure = intercept.identify(repo, "check.py:1: in test\nE   AssertionError: nope")
    assert failure == intercept.Failure("AssertionError", "check.py", 1)
    assert not intercept.identify(repo, 'File "../outside.py", line 2').file


def test_wrapped_unittest_failure(repo, capsys):
    Path("example.py").write_text(
        "import unittest\nclass Example(unittest.TestCase):\n"
        "    def test(self): self.assertEqual(1,2)\nunittest.main()\n"
    )
    assert wrapped("example.py") == 1
    text = capsys.readouterr().err
    assert "example.py:3" in text and "Suggested check" in text


def test_diagnostics_never_change_exit(repo, monkeypatch):
    def fail(*args):
        raise OSError("blocked")

    monkeypatch.setattr(intercept, "diagnose", fail)
    assert wrapped("-c", "raise SystemExit(19)") == 19
