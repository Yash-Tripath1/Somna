"""Protocol tests always run. Native execution is enabled by an explicit test binary."""

import hashlib
import json
import os
import subprocess
from types import SimpleNamespace

import pytest

from somna import check_cli, native, workspace
from somna.checks import KINDS
from somna.cli import main
from somna.sources import git


def test_timeout_is_retriable(monkeypatch, tmp_path):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args, kwargs["timeout"])

    monkeypatch.setattr(native, "executable", lambda x: x)
    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(ValueError, match="timed out"):
        native.collect(tmp_path, "reader", [])


def test_protocol():
    data = b"a\0b\n"
    raw = native.MAGIC + b"sa.py\0\1" + len(data).to_bytes(8, "little") + data
    raw += b"?dir/x\0\4rremoved\0\2rlink\0\3"
    entries, bodies = native.decode(
        raw, [("a.py", b"s"), ("dir/x", b"?"), ("removed", b"r"), ("link", b"r")]
    )
    assert entries == {
        "a.py": ["100755", hashlib.sha256(data).hexdigest(), 4],
        "dir/x": None,
        "link": ["unsupported", None, -1],
    }
    assert bodies == {"a.py": data}


@pytest.mark.parametrize(
    "tail",
    [
        b"",
        b"swrong.py\0\2",
        b"sa.py\0\4",
        b"sa.py\0\2junk",
        b"sa.py\0\1",
        b"sa.py\0\1" + (2**63).to_bytes(8, "little"),
        b"sa.py\0\1" + (5).to_bytes(8, "little") + b"x",
    ],
)
def test_malformed(tail):
    with pytest.raises(ValueError):
        native.decode(native.MAGIC + tail, [("a.py", b"s")])


def test_failure_discards_even_a_valid_frame(monkeypatch, tmp_path):
    monkeypatch.setattr(native, "executable", lambda x: x)
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(a, 1, native.MAGIC + b"sa.py\0\2", b"changed"),
    )
    with pytest.raises(ValueError, match="changed"):
        native.collect(tmp_path, "reader", [("a.py", b"s")])


@pytest.fixture
def reader():
    if "SOMNA_TEST_READER" not in os.environ:
        pytest.skip("set SOMNA_TEST_READER to the absolute path of the trusted test build")
    return native.executable(os.environ["SOMNA_TEST_READER"])


@pytest.fixture
def project(tmp_path):
    repo = tmp_path / "checkout"
    repo.mkdir()
    git(repo, "init", "--template=", "--object-format=sha1", "-q", "-b", "main")
    (repo / "docs").mkdir()
    (repo / "docs/note.md").write_text("[example](../a.py)")
    (repo / "a.py").write_bytes(b"pass\n")
    (repo / "empty.toml").touch()
    (repo / ".gitignore").write_text("ignored.py\n")
    git(repo, "add", ".")
    git(
        repo,
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "user.name=Test",
        "-c",
        "commit.gpgSign=false",
        "commit",
        "-qm",
        "base",
    )
    return repo


def test_inventory_equivalence(project, reader):
    (project / "docs/make.bat").write_bytes(b"echo test")
    (project / "check.CMD").write_bytes(b"echo test")
    (project / "ignored.py").write_bytes(b"invalid")
    (project / "a.py").unlink()
    (project / "file with space.py").write_bytes(b"\x00\xff")
    (project / "docs/caf\u00e9.md").write_bytes(b"hello")
    (project / "big.py").write_bytes(b"a" * (workspace.LIMIT + 1))
    for kinds, scopes in [(None, []), (KINDS, []), (KINDS, ["docs"]), (None, ["absent"])]:
        assert workspace.snapshot(project, scopes, kinds) == workspace.snapshot(
            project, scopes, kinds, reader=reader
        )


def test_helper_rejects_bad_request(project, reader):
    result = subprocess.run(
        [reader],
        cwd=project,
        input=native.MAGIC + b"ra.py\0r../outside\0",
        capture_output=True,
        timeout=10,
    )
    assert result.returncode != 0


def test_cli_rejects_invalid_helper(project, tmp_path, capsys):
    args = [
        "check",
        "--repo",
        str(project),
        "--reader",
        "reader.exe",
        "--state-dir",
        str(tmp_path / "state"),
    ]
    assert main(args) == 1
    assert "--worktree" in capsys.readouterr().err
    assert main([*args, "--worktree"]) == 1
    assert "absolute" in capsys.readouterr().err
    assert not (tmp_path / "state").exists()


def test_native_watch_and_cache(project, reader, tmp_path, monkeypatch, capsys):
    args = ["--worktree", "--repo", str(project), "--state-dir", str(tmp_path / "state"), "--json"]
    assert main(["check", *args]) == 0
    baseline = json.loads(capsys.readouterr().out)
    step = 0

    def edit(_):
        nonlocal step
        step += 1
        if step == 1:
            (project / "a.py").unlink()
        elif step == 2:
            (project / "a.py").write_text("pass")
        else:
            raise KeyboardInterrupt

    # subprocess.wait can also sleep on POSIX. Only advance edits on watch polls.
    monkeypatch.setattr(check_cli, "time", SimpleNamespace(sleep=edit))
    assert main(["watch", *args, "--reader", str(reader)]) == 0
    reports = [json.loads(s) for s in capsys.readouterr().out.splitlines()]
    assert len(reports) == 3
    assert reports[0]["reader"] == "native" and reports[0]["evidence"] == baseline["evidence"]
    assert reports[0]["parsed"] == []
    assert reports[1]["added"] == [["docs/note.md", 1, "missing-link", "a.py"]]
    assert reports[2]["cleared"] == reports[1]["added"]


def test_failed_read_does_not_publish(project, reader, tmp_path, monkeypatch, capsys):
    args = [
        "check",
        "--worktree",
        "--repo",
        str(project),
        "--reader",
        str(reader),
        "--state-dir",
        str(tmp_path / "state"),
        "--json",
    ]
    assert main(args) == 0
    report = json.loads(capsys.readouterr().out)
    state = tmp_path / "state"
    before = {p: p.read_bytes() for p in state.iterdir()}
    (project / "a.py").write_text("def invalid(")

    def bad(*args, **kwargs):
        raise ValueError("reader failed")

    monkeypatch.setattr(native, "collect", bad)
    assert main(args) == 1
    assert "reader failed" in capsys.readouterr().err
    assert report["reader"] == "native"
    assert before == {p: p.read_bytes() for p in state.iterdir()}


def test_shared_scan_parser_limit_is_not_task_limit(project, reader, tmp_path, capsys):
    (project / "big.py").write_bytes(b"a" * (workspace.LIMIT + 1))
    (project / "somna.toml").write_text(
        '[responsibilities.task]\nrunner="ruff"\ntargets=["big.py","docs"]\n'
    )
    opts = ["--repo", str(project), "--json", "--state-dir", str(tmp_path)]
    for extra in [[], ["--reader", str(reader)]]:
        assert main(["check", "--worktree", *opts, *extra]) == 2
        result = json.loads(capsys.readouterr().out)
        assert result["issues"][0][2] == "unsupported"
        assert main(["plan", *opts, *extra]) == 2
        assert result["responsibilities"] == json.loads(capsys.readouterr().out)
        assert "big.py" not in result["responsibilities"][0]["blocked"]


def test_runner_parity(project, reader, tmp_path, capsys):
    (project / "somna.toml").write_text(
        '[responsibilities.sample]\nrunner="unittest"\ntargets=["tests"]\n'
    )
    (project / "tests").mkdir()
    (project / "tests/test_case.py").write_text(
        "import unittest, a\nclass T(unittest.TestCase):\n def test_one(self): pass\n"
    )

    def invoke(*args):
        rc = main([*args, "--repo", str(project), "--json", "--state-dir", str(tmp_path / "state")])
        return rc, json.loads(capsys.readouterr().out)[0]

    code, r = invoke("run", "sample", "--reader", str(reader))
    assert code == 0 and r["ran"] and r["reader"] == "native"
    assert r["discovered"] == ["a.py"]
    code, again = invoke("run", "sample")
    assert code == 0 and not again["ran"] and r["fingerprint"] == again["fingerprint"]
    (project / "a.py").write_text("x=1")
    code, changed = invoke("plan", "--reader", str(reader))
    assert code == 2 and changed["status"] == "stale" and changed["changed"] == ["a.py"]
