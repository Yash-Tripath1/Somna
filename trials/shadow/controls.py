"""Replay the same errors with a complete and an intentionally incomplete input list."""

import argparse
import io
import json
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

from somna.cli import main
from somna.sources import git

TEST = """import unittest
import app

class Verify(unittest.TestCase):
    def test_value(self):
        self.assertEqual(app.X, 42)
"""


def trial(folder, declared):
    repo = folder / "project"
    repo.mkdir()
    git(repo, "init", "--template=", "--object-format=sha1", "-q", "-b", "main")
    (repo / "tests").mkdir()
    (repo / "somna.toml").write_text(
        '[responsibilities.unit]\nrunner="unittest"\ntargets=["tests"]\n'
        + ('inputs=["app.py"]\n' if declared else "")
    )
    (repo / "tests/test_app.py").write_text(TEST)
    for step, path, content in [
        ("baseline", "app.py", "X = 42"),
        ("unrelated", "notes.md", "working note"),
        ("source regression", "app.py", "X = 17"),
        ("source repair", "app.py", "X = 42"),
        ("test regression", "tests/test_app.py", TEST.replace("42", "99")),
        ("test repair", "tests/test_app.py", TEST),
    ]:
        (repo / path).write_text(content)
        stream = io.StringIO()
        with redirect_stdout(stream):
            code = main(
                ["shadow", "--repo", str(repo), "--state-dir", str(folder / "state"), "--json"]
            )
        result = json.loads(stream.getvalue())
        yield dict(declared=declared, step=step, code=code, **result)


def main_pilot():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("x", encoding="utf8", newline="\n") as out:
        for declared in (True, False):
            with tempfile.TemporaryDirectory() as folder:
                for row in trial(Path(folder), declared):
                    print(row["declared"], row["step"], row["code"], row["missed"])
                    out.write(json.dumps(row, separators=(",", ":")) + "\n")
                    out.flush()


if __name__ == "__main__":
    main_pilot()
