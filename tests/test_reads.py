import os
import subprocess
import sys

import pytest

from somna import reads, tasks
from somna.sources import git


def test_observation(tmp_path):
    data = tmp_path / "config.ini"
    data.write_text("visible")
    output = tmp_path / "observation"
    (tmp_path / "test_probe.py").write_text(
        "import unittest, os\nfrom pathlib import Path\n"
        "class Probe(unittest.TestCase):\n"
        " def test_reads(self):\n"
        "  Path('output.txt').write_text('test')\n"
        "  os.chdir('sub')\n"
        "  assert Path('../config.ini').read_text() == 'visible'\n"
    )
    (tmp_path / "sub").mkdir()
    command = [sys.executable, "-B", "-m", "unittest", "discover", "-s", "."]
    subprocess.run(reads.instrument(command, output), cwd=tmp_path, check=True)
    assert b"config.ini" not in output.read_bytes()
    observed, child, network = reads.decode(output)
    assert not child and not network
    before = {"config.ini": ["100644", "hash", 7]}
    assert reads.match(observed, before, {**before, "output.txt": ["100644", "hash", 4]}) == {
        "config.ini"
    }
    for after in ({}, {"config.ini": ["100644", "new", 7]}):
        with pytest.raises(ValueError):
            reads.match(observed, before, after)


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"SOMNA-READS-1\n",
        b"SOMNA-READS-2\nOPEN\nEND\n",
        b"SOMNA-READS-3\nOPEN\nNONE\n../value\nEND\n",
        b"SOMNA-READS-3\nOPEN\nUNKNOWN\nEND\n",
    ],
)
def test_bad_observation(tmp_path, data):
    output = tmp_path / "log"
    output.write_bytes(data)
    with pytest.raises(ValueError):
        reads.decode(output)


@pytest.fixture
def project(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "--template=", "--object-format=sha1", "-q", "-b", "main")
    (repo / "tests").mkdir()
    (repo / "somna.toml").write_text(
        '[responsibilities.unit]\nrunner="unittest"\ntargets=["tests"]\ntrace_reads=true\n'
    )
    (repo / "value.txt").write_text("42")
    (repo / ".gitignore").write_text("ignored.txt\n")
    (repo / "ignored.txt").write_text("ignore me")
    (repo / "tests/test_value.py").write_text(
        "import unittest\nfrom pathlib import Path\n"
        "class Value(unittest.TestCase):\n"
        " def test_value(self):\n"
        "  Path('ignored.txt').read_text()\n"
        "  assert Path('value.txt').read_text() == '42'\n"
    )
    return repo


def test_learn_reuse_change_repair(project, tmp_path):
    def run():
        return tasks.run_one(project, tmp_path, "unit")

    first = run()
    assert first["status"] == "passed" and first["runtime_inputs"] == ["value.txt"]
    (project / "notes.md").write_text("unrelated")
    assert not run()["ran"]
    value = project / "value.txt"
    stamp = value.stat()
    value.write_text("17")
    os.utime(value, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    item = run()
    assert item["changed"] == ["value.txt"] and item["status"] == "failed"
    assert tasks.plan(project, tmp_path)[0]["runtime_inputs"] == ["value.txt"]
    value.write_text("42")
    assert run()["status"] == "passed"
    value.unlink()
    assert tasks.plan(project, tmp_path)[0]["status"] == "stale"


def test_subprocess_tracks_new_files_and_changes(project, tmp_path):
    test = project / "tests/test_value.py"
    test.write_text(
        "import unittest, subprocess, sys\n"
        "class Value(unittest.TestCase):\n"
        " def test_value(self):\n"
        "  subprocess.run([sys.executable,'-c',\"from pathlib import Path; assert Path('value.txt').read_text() == '42'\"],check=True)\n"
    )

    def run():
        return tasks.run_one(project, tmp_path, "unit")

    first = run()
    assert first["trace_workspace"] and first["status"] == "passed"
    assert not run()["ran"]
    (project / "notes.md").write_text("unrelated")
    assert run()["ran"]
    (project / "value.txt").write_text("17")
    assert run()["status"] == "failed"
    assert tasks.plan(project, tmp_path)[0]["trace_workspace"]


def test_mutation_cannot_train(project, tmp_path):
    test = project / "tests/test_value.py"
    test.write_text(test.read_text() + "  Path('value.txt').write_text('17')\n")
    result = tasks.run_one(project, tmp_path, "unit")
    assert result["exit_code"] == 0 and result["status"] == "unstable"
    assert not result["runtime_inputs"]


def test_no_trace_cannot_pass(project, tmp_path, monkeypatch):
    def invalid(path):
        raise ValueError("no observation")

    monkeypatch.setattr(reads, "decode", invalid)
    result = tasks.run_one(project, tmp_path, "unit")
    assert result["status"] == "unconfirmed" and result["ran"]


def test_upstream_learned_inputs(project, tmp_path):
    config = project / "somna.toml"
    config.write_text(
        config.read_text()
        + '[responsibilities.child]\nrunner="unittest"\ntargets=["tests"]\ndepends_on=["unit"]\n'
    )
    assert tasks.run_one(project, tmp_path, "unit")["status"] == "passed"
    assert tasks.run_one(project, tmp_path, "child")["status"] == "passed"
    (project / "value.txt").write_text("17")
    child = tasks.plan(project, tmp_path, ["child"])[0]
    assert child["changed_dependencies"] == ["unit"] and child["status"] == "blocked"


@pytest.mark.parametrize(
    "runner,setting", [("ruff", "true"), ("pytest", "1"), ("unittest", '"false"')]
)
def test_reject_invalid_settings(project, runner, setting):
    config = project / "somna.toml"
    config.write_text(config.read_text().replace("unittest", runner).replace("true", setting))
    with pytest.raises(ValueError, match="trace_reads"):
        tasks.config(project)
