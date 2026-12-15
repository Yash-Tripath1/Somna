from somna.sources import generate, git, history, read_inputs


def test_reproducible_root_and_window(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for p in (a, b):
        generate(p, 23, 6, 4)
    whole = history(a)
    assert whole == history(b)
    assert whole.events[0].parent is None and "README.md" in whole.events[0].paths
    tail = history(a, limit=2)
    assert tail.truncated and tail.scope()["base"] == whole.events[3].snapshot
    assert tail.events[0].paths == whole.events[4].paths
    (a / "README.md").write_text("dirty")
    assert read_inputs(a, tail.events[-1].snapshot)["README.md"].startswith("somna-example:")
    assert (a / "README.md").read_text() == "dirty"


def test_merge_rename_delete_binary_and_revert(tmp_path):
    # Handwritten stream has a side branch and non-monotonic timestamps.
    git(tmp_path, "init", "--template=", "-b", "main")

    def commit(i, ops, branch="main", parents=""):
        return (
            f"commit refs/heads/{branch}\nmark :{i}\ncommitter Test <test@example.invalid> {1600000000 - i} +0000\n"
            f"data 1\nx\n{parents}{ops}\n\n"
        )

    stream = (
        commit(1, "M 100644 inline README.md\ndata 4\nabcd")
        + commit(2, "R README.md old.txt")
        + commit(3, "M 100644 inline extra\ndata 1\ny", "side", "from :1\n")
        + commit(
            4, "D old.txt\nM 100644 inline README.md\ndata 2\nx\0", "main", "from :2\nmerge :3\n"
        )
        + commit(5, "M 100644 inline README.md\ndata 4\nabcd")
    )
    git(tmp_path, "fast-import", "--quiet", data=stream.encode())
    trace = history(tmp_path)
    a, b, c, d = trace.events
    assert trace.scope()["merges"] == 1 and c.parent == b.snapshot
    assert a.timestamp > d.timestamp and b.paths == ("README.md", "old.txt")
    assert "D" in c.changes and read_inputs(tmp_path, c.snapshot)["README.md"] is None
    assert read_inputs(tmp_path, d.snapshot) == read_inputs(tmp_path, a.snapshot)
