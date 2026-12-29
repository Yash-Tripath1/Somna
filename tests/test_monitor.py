import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from somna import check_cli
from somna.checks import links, parse
from somna.cli import main
from somna.monitor import scan
from somna.sources import git


@pytest.fixture
def history(tmp_path):
    repo = tmp_path / "git"
    repo.mkdir()
    git(repo, "init", "--template=", "--object-format=sha1", "-q", "-b", "main")
    data = bytearray()
    for i, changes in enumerate(
        (
            {
                "docs/a.md": "[ref](../guide.txt#installation)",
                "guide.txt": "a",
                "src/a.py": "raise AssertionError",
                "project.toml": "[a]",
            },
            {"guide.txt": None, "src/a.py": "def x(:", "extra.py": "pass"},
            {"guide.txt": "fixed", "extra.py": None, "project.toml": "[", "src/a.py": "pass"},
        )
    ):
        data.extend(
            f"commit refs/heads/main\ncommitter Dev <dev@example.com> {1609459200 + i} +0000\ndata 1\nx\n".encode()
        )
        for path, body in changes.items():
            if body is None:
                data.extend(f"D {path}\n".encode())
            else:
                data.extend(f"M 100644 inline {path}\ndata {len(body.encode())}\n{body}\n".encode())
        data.extend(b"\n")
    git(repo, "fast-import", "--quiet", data=bytes(data))
    return repo, git(repo, "rev-list", "--reverse", "HEAD").decode().splitlines()


def test_target_only_change_and_recovery(history, tmp_path):
    repo, ids = history
    first, second, last = [scan(repo, i, ["docs"], tmp_path) for i in ids]
    assert not first["issues"] and first["links"] == 1
    assert second["reused"] == ["docs/a.md"] and not second["parsed"]
    assert second["issues"] == [["docs/a.md", 1, "missing-link", "guide.txt"]]
    assert last["cleared"] == second["added"] and not last["issues"]
    assert scan(repo, ids[0], ["src"], tmp_path)["baseline"] is None


def test_full_identical_and_removed(history, tmp_path):
    repo, ids = history
    for i in ids:
        fast = scan(repo, i, (), tmp_path / "fast")
        full = scan(repo, i, (), tmp_path / "full", True)
        assert fast["evidence"] == full["evidence"] and fast["added"] == full["added"]
        assert not full["reused"]
    assert fast["removed"] == ["extra.py"]
    assert fast["issues"][0][2] == "toml"
    assert {i[2] for i in fast["cleared"]} == {"syntax", "missing-link"}


def test_corrupt_and_version(history, tmp_path, monkeypatch):
    repo, ids = history
    result = scan(repo, ids[0], (), tmp_path)
    path = Path(result["state"])
    path.write_bytes(b"{")
    with pytest.raises(ValueError, match="--full"):
        scan(repo, ids[0], (), tmp_path)
    assert scan(repo, ids[0], (), tmp_path, True)["parsed"]
    monkeypatch.setattr("somna.monitor.VERSION", "changed")
    assert not scan(repo, ids[0], (), tmp_path)["reused"]
    with pytest.raises(ValueError):
        scan(repo, "--help", (), tmp_path)
    with pytest.raises(ValueError):
        scan(repo, "HEAD", ["../outside"], tmp_path)
    assert scan(repo, "HEAD", ["src", "absent"], tmp_path)["issues"][0][2] == "empty"


def test_filters():
    text = "[x](../file%20name.md#go) [x](#here) [x](https://a) ![img](image)\n"
    text += "~~~python\n[x](bad)\n~~~\n\x60[x](bad)\x60\n[x](a/../b?y=1)"
    assert list(links("docs/a.md", text, [])) == [
        [1, "file name.md", "../file name.md"],
        [6, "docs/b", "a/../b"],
    ]
    assert parse("a", "Python", None)["issues"][0][0] == "unsupported"
    assert parse("a", "Markdown", b"\xff")["issues"][0][0] == "unsupported"
    assert parse("a", "Python", b"return 2")["issues"][0][0] == "syntax"


def test_cli(history, tmp_path, capsys):
    repo, ids = history
    opts = ["--repo", str(repo), "--state-dir", str(tmp_path), "--json"]
    out = tmp_path / "packet.md"
    assert main(["check", *opts, "--rev", ids[0]]) == 0
    assert json.loads(capsys.readouterr().out)["files"] == 3
    assert main(["check", *opts, "--rev", ids[1], "--packet", str(out)]) == 2
    report = json.loads(capsys.readouterr().out)
    assert report["baseline"] == ids[0] and report["files"] == 4
    assert "guide.txt" in out.read_text(encoding="utf8")
    assert main(["check", *opts, "--packet", str(out)]) == 1


def test_watch(history, tmp_path, monkeypatch, capsys):
    repo, ids = history
    stream = iter([ids[0], ids[0], ids[1]])

    def advance(*args):
        try:
            return next(stream)
        except StopIteration as exc:
            raise KeyboardInterrupt from exc

    monkeypatch.setattr(check_cli, "resolve", advance)
    monkeypatch.setattr(check_cli, "time", SimpleNamespace(sleep=lambda t: None))
    assert main(["watch", "--repo", str(repo), "--state-dir", str(tmp_path), "--json"]) == 0
    assert [json.loads(line)["commit"] for line in capsys.readouterr().out.splitlines()] == ids[:2]


def test_state_replace_retries_only_transient_windows_errors(tmp_path, monkeypatch):
    from somna import monitor

    target = tmp_path / "state.json"
    monitor.persist(target, {"id": 1})
    replace = monitor.os.replace
    attempts = []

    def busy(src, dst):
        attempts.append(1)
        if len(attempts) == 1:
            err = PermissionError("busy")
            err.winerror = 32
            raise err
        replace(src, dst)

    monkeypatch.setattr(monitor.os, "replace", busy)
    monitor.persist(target, {"id": 2})
    assert monitor.load(target) == {"id": 2} and len(attempts) == 2

    def denied(src, dst):
        raise PermissionError("denied")

    monkeypatch.setattr(monitor.os, "replace", denied)
    with pytest.raises(PermissionError):
        monitor.persist(target, {"id": 3})
    assert monitor.load(target) == {"id": 2} and list(tmp_path.iterdir()) == [target]


def test_labels_and_line_moves(tmp_path, monkeypatch):
    from somna import monitor

    monkeypatch.setattr(monitor, "resolve", lambda repo, rev: rev)
    files = {"a.md": b"[ref](labels/policy)", "b.md": b"(labels/policy)="}
    monkeypatch.setattr(
        monitor,
        "inventory",
        lambda repo, rev: {
            p: ["100644", monitor.digest(v.hex()), len(v)] for p, v in files.items()
        },
    )
    monkeypatch.setattr(
        monitor, "contents", lambda repo, requests: [(p, files[p]) for p, _, _ in requests]
    )

    def check():
        return scan(tmp_path, state_dir=tmp_path)

    assert check()["label_matches"] == 1
    files["b.md"] = b"~~~\n(labels/policy)=\n~~~"
    broken = check()
    assert broken["reused"] == ["a.md"] and len(broken["added"]) == 1
    files["a.md"] = b"\n[ref](labels/policy)"
    moved = check()
    assert not moved["added"] and not moved["cleared"] and moved["issues"][0][1] == 2
    files["b.md"] = b"(labels/policy)="
    assert len(check()["cleared"]) == 1
