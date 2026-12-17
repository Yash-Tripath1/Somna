"""Protocol tests always run. Native execution is enabled by an explicit test binary."""

import hashlib
import os
import subprocess

import pytest

from somna import native, workspace
from somna.checks import KINDS
from somna.sources import git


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
