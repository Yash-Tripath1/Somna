import json

import pytest

from somna.challenge import PY, TOML, fixture
from somna.cli import main
from somna.receipts import capture, inspect_receipt, scope
from somna.sources import git


def test_lifecycle(tmp_path, capsys):
    repo = tmp_path / "repo"
    commits = fixture(repo)["commits"]
    receipt, packet = tmp_path / "case.json", tmp_path / "investigate.md"

    def run(cmd, n, *args):
        return main([cmd, "--repo", str(repo), "--rev", commits[n - 1], *map(str, args)])

    record = [
        "--task",
        "Example",
        "--input",
        TOML,
        "--output",
        PY,
        "--verdict",
        "pass",
        "--out",
        receipt,
    ]
    assert run("record", 1, *record) == 0
    assert run("record", 2, *record) == 1
    assert run("status", 2, receipt) == 2
    assert "stale" in capsys.readouterr().out
    assert run("status", 4, receipt) == 0
    assert "matching-pass" in capsys.readouterr().out
    assert run("stale", 5, receipt) == 2
    assert run("explain", 13, receipt) == 0
    assert "absent" in capsys.readouterr().out
    assert run("prepare", 2, receipt, "--out", packet) == 0
    body = packet.read_text(encoding="utf8")
    assert "stale" in body and PY in body and commits[1] in body and "def main" not in body
    assert run("prepare", 4, receipt, "--out", packet) == 1
    data = json.loads(receipt.read_text())
    data["verdict"] = "fail"
    receipt.write_text(json.dumps(data))
    assert run("status", 1, receipt) == 1


def test_failure_and_nonregular(tmp_path):
    repo = tmp_path / "repo"
    fixture(repo)
    path = tmp_path / "failure.json"
    assert (
        main(
            [
                "record",
                "--repo",
                str(repo),
                "--task",
                "check",
                "--input",
                PY,
                "--verdict",
                "fail",
                "--out",
                str(path),
            ]
        )
        == 0
    )
    assert inspect_receipt(repo, "HEAD", path)[-1] == "matching-fail"
    assert main(["status", "--repo", str(repo), str(path)]) == 2
    git(
        repo,
        "fast-import",
        "--quiet",
        data=(
            b"commit refs/heads/main\ncommitter Test <test@example.invalid> 1700000000 +0000\n"
            b"data 1\nx\nfrom refs/heads/main^0\nM 120000 inline src/demo.py\ndata 4\nlink\n\n"
        ),
    )
    assert capture(repo, "HEAD", [PY])["files"][PY] == "unsupported"
    assert inspect_receipt(repo, "HEAD", path)[-1] == "unknown"


@pytest.mark.parametrize(
    "path", ["../x", "/file", "a//b", "*.py", "a|b", "a\n# go", "a\\b", "a/./b"]
)
def test_literal_paths(path):
    with pytest.raises(ValueError):
        scope("example", [path], [], "pass")
