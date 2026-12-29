import json
from types import SimpleNamespace

import pytest

from somna import check_cli, workspace
from somna.cli import main
from somna.monitor import scan
from somna.sources import git


@pytest.fixture
def repo(tmp_path):
    directory = tmp_path / "example"
    directory.mkdir()
    git(directory, "init", "--template=", "--object-format=sha1", "-q", "-b", "main")
    (directory / "README.md").write_text("[sample](folder/target.txt)")
    (directory / "folder").mkdir()
    (directory / "folder/target.txt").write_text("exists")
    (directory / "a.py").write_text("pass")
    (directory / ".gitignore").write_text("ignored.py\n")
    git(directory, "add", ".")
    git(
        directory,
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "user.name=Example",
        "-c",
        "commit.gpgSign=false",
        "commit",
        "-qm",
        "example",
    )
    return directory


def test_disk_mode(repo, tmp_path):
    def current():
        return scan(repo / "folder", state_dir=tmp_path, worktree=True)

    first = current()
    assert not first["issues"] and first["worktree"]
    assert scan(repo, state_dir=tmp_path)["baseline"] is None
    (repo / "a.py").write_text("def x(): pass")
    git(repo, "add", "a.py")
    assert current()["parsed"] == ["a.py"]
    (repo / "a.py").write_text("def x(")
    (repo / "ignored.py").write_text("def bad(")
    (repo / "new.toml").write_text("invalid")
    (repo / "folder/target.txt").unlink()
    report = current()
    assert report["parsed"] == ["a.py", "new.toml"]
    assert report["reused"] == ["README.md"]
    assert {x[2] for x in report["issues"]} == {"missing-link", "toml", "syntax"}
    assert not scan(repo, state_dir=tmp_path)["issues"]
    (repo / "new.toml").unlink()
    assert current()["removed"] == ["new.toml"]
    assert (
        scan(repo, worktree=True, full=True, state_dir=tmp_path)["evidence"]
        == current()["evidence"]
    )


def test_linked_worktree_pointer_identity(tmp_path):
    marker = tmp_path / ".git"
    marker.write_text("gitdir: /first")
    before = workspace.checkout_identity(tmp_path)
    (tmp_path / "new.md").write_text("unrelated")
    assert workspace.checkout_identity(tmp_path) == before
    marker.write_text("gitdir: /other")
    assert workspace.checkout_identity(tmp_path) != before


def test_script_permissions(repo):
    import os

    path = repo / "make.bat"
    path.write_bytes(b"echo test")
    path.chmod(0o755)
    files, _ = workspace.snapshot(repo, ["make.bat"])
    assert files["make.bat"][0] == ("100644" if os.name == "nt" else "100755")


def test_handle_write_permission_change(repo, monkeypatch):
    import os
    from types import SimpleNamespace

    source = workspace.inspect_path(repo, "a.py")
    fields = {
        k: getattr(source, k) for k in ("st_ino", "st_dev", "st_size", "st_ctime_ns", "st_mtime_ns")
    }
    changed = SimpleNamespace(**fields, st_mode=source.st_mode ^ 0o200)
    monkeypatch.setattr(os, "fstat", lambda _: changed)
    with pytest.raises(ValueError, match="replaced during scan"):
        workspace.read_file(repo, "a.py", source, 1024)


def test_replaced_while_open(repo, monkeypatch):
    from types import SimpleNamespace

    source = workspace.inspect_path(repo, "a.py")
    other = SimpleNamespace(st_ino=source.st_ino + 1, st_dev=source.st_dev)
    monkeypatch.setattr(workspace, "inspect_path", lambda *_: other)
    with pytest.raises(ValueError, match="changed during scan"):
        workspace.read_file(repo, "a.py", source, 1024)


def test_same_size_replacement_before_open(repo):
    import os

    name = repo / "a.py"
    original = name.stat()
    replacement = repo / "other.py"
    replacement.write_bytes(b"1+23")
    os.utime(replacement, ns=(original.st_atime_ns, original.st_mtime_ns))
    replacement.replace(name)
    assert name.stat().st_mtime_ns == original.st_mtime_ns
    with pytest.raises(ValueError, match="replaced during scan"):
        workspace.read_file(repo, "a.py", original, 1024)


def test_never_follow_link(repo, tmp_path, monkeypatch):
    outside = tmp_path / "private.py"
    outside.write_text("def broken(")
    try:
        (repo / "alias.py").symlink_to(outside)
    except OSError:
        # Windows may deny symlink creation. Exercise its reparse point path instead.
        import stat
        from pathlib import Path
        from types import SimpleNamespace

        alias = repo / "alias.py"
        alias.write_text("def broken(")
        original = Path.lstat

        def inspect(path):
            if path == alias:
                return SimpleNamespace(
                    st_mode=stat.S_IFREG, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT
                )
            return original(path)

        monkeypatch.setattr(Path, "lstat", inspect)
    report = scan(repo, state_dir=tmp_path, worktree=True)
    assert report["issues"][0][2] == "unsupported"


def test_shared_poll(repo, tmp_path, monkeypatch, capsys):
    (repo / "somna.toml").write_text(
        '[responsibilities.audit]\nrunner="unittest"\ntargets=["folder"]\ninputs=["a.py","README.md"]\n'
    )
    calls, reads = [], []
    old_git = workspace.git
    old_read = workspace.read_file

    def counted_git(root, cmd, *args):
        calls.append(cmd)
        return old_git(root, cmd, *args)

    def counted_read(root, path, *args):
        reads.append(path)
        return old_read(root, path, *args)

    monkeypatch.setattr(workspace, "git", counted_git)
    monkeypatch.setattr(workspace, "read_file", counted_read)
    opts = ["--repo", str(repo / "folder"), "--state-dir", str(tmp_path), "--json"]
    assert main(["check", "--worktree", *opts]) == 0
    report = json.loads(capsys.readouterr().out)
    assert calls == ["rev-parse", "ls-files"]
    assert sorted(reads) == ["README.md", "a.py", "folder/target.txt", "somna.toml"]
    for extra in [[], ["--scope", "README.md"]]:
        assert main(["check", "--worktree", *opts, *extra]) == 0
        row = json.loads(capsys.readouterr().out)
        assert row["responsibilities"] == report["responsibilities"]
    assert main(["plan", *opts]) == 2
    assert json.loads(capsys.readouterr().out) == report["responsibilities"]


def test_idle_backoff_and_same_stat_edit(repo, tmp_path, monkeypatch, capsys):
    import os

    delays = []
    path = repo / "a.py"

    def step(delay):
        delays.append(delay)
        if len(delays) == 3:
            old = path.stat()
            path.write_bytes(b"x =(")
            os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns))
            assert path.stat().st_size == old.st_size
        elif len(delays) == 5:
            raise KeyboardInterrupt

    monkeypatch.setattr(check_cli, "time", SimpleNamespace(sleep=step))
    assert (
        main(
            [
                "watch",
                "--worktree",
                "--json",
                "--repo",
                str(repo),
                "--interval",
                "2",
                "--max-interval",
                "7",
                "--state-dir",
                str(tmp_path),
            ]
        )
        == 0
    )
    assert delays == [2, 4, 7, 2, 4]
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(events) == 2 and events[-1]["issues"][0][2] == "syntax"


def test_watcher_reports_only_changes(repo, tmp_path, capsys, monkeypatch):
    n = 0

    def edit(_):
        nonlocal n
        n += 1
        if n == 2:
            (repo / "b.py").write_text("def broken(")
        if n == 3:
            raise KeyboardInterrupt

    monkeypatch.setattr(check_cli, "time", SimpleNamespace(sleep=edit))
    assert (
        main(["watch", "--worktree", "--json", "--repo", str(repo), "--state-dir", str(tmp_path)])
        == 0
    )
    rows = [json.loads(s) for s in capsys.readouterr().out.splitlines()]
    assert len(rows) == 2 and rows[1]["parsed"] == ["b.py"]
    assert rows[1]["issues"][0][2] == "syntax"
