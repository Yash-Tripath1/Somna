"""Run the frozen Black link case from the repository root or audit recorded results."""

import argparse
import io
import json
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

from somna.cli import main
from somna.sources import git
from trials.workflow.black_incident import COMMITS, TARGET

ARMS = {"reuse": None, "tiny": 0.01, "audit": 2.0, "declared": None}

TEST = f"""import unittest
from pathlib import Path

class Link(unittest.TestCase):
    def test_target(self):
        target = {TARGET!r}
        if "](" + target + ")" in Path("README.md").read_text(encoding="utf8"):
            self.assertTrue(Path(target).is_file())
"""


def replay(source, folder, name):
    repo = folder / "repo"
    repo.mkdir()
    git(repo, "init", "--template=", "--object-format=sha1", "-q", "-b", "main")
    (repo / "tests").mkdir()
    (repo / "tests/test_link.py").write_text(TEST, encoding="utf8")
    target = repo / TARGET
    target.parent.mkdir(parents=True)
    (repo / "docs/.keep").touch()
    paths = ["README.md"] + (["docs"] if name == "declared" else [])
    (repo / "somna.toml").write_text(
        '[responsibilities.link]\nrunner="unittest"\ntargets=["tests"]\ninputs='
        + json.dumps(paths),
        encoding="utf8",
    )
    options = ["shadow", "--repo", str(repo), "--state-dir", str(folder / "state"), "--json"]
    if ARMS[name] is not None:
        options.extend(["--audit-budget", str(ARMS[name])])
    for commit in COMMITS:
        (repo / "README.md").write_bytes(git(source, "show", commit + ":README.md"))
        if git(source, "ls-tree", commit, "--", TARGET):
            target.write_bytes(git(source, "show", commit + ":" + TARGET))
        elif target.is_file():
            target.unlink()
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(options)
        yield dict(arm=name, commit=commit, exit_code=code, **json.loads(output.getvalue()))


def audit(rows):
    if [(r["arm"], r["commit"]) for r in rows] != [(a, c) for a in ARMS for c in COMMITS]:
        raise ValueError("incomplete trial")
    for name in ARMS:
        group = [r for r in rows if r["arm"] == name]
        actions = []
        for r, expected in zip(group, ["passed", "failed", "failed", "passed"], strict=True):
            a, b = r["selected"]["tasks"]["link"], r["full"]["tasks"]["link"]
            missed = not a["ran"] and expected == "failed"
            if (
                r["incomplete"]
                or r["disagreements"]
                or not b["ran"]
                or b["status"] != expected
                or a["fingerprint"] != b["fingerprint"]
                or r["missed"] != (["link"] if missed else [])
                or (a["ran"] and a["status"] != expected)
                or r["exit_code"] != (2 if expected == "failed" else 0)
            ):
                raise ValueError((name, r["commit"]))
            actions.append(a.get("decision", "required" if a["ran"] else "reuse"))
        print(
            name,
            actions,
            "misses",
            sum(len(r["missed"]) for r in group),
            "arm seconds",
            [round(sum(r[k]["seconds"] for r in group), 3) for k in ("selected", "full")],
        )
        print("conversion", group[1]["selected"]["tasks"]["link"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--black", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if bool(args.black) != bool(args.out):
        parser.error("pass both --black and --out to replay")
    if args.out:
        with args.out.open("x", encoding="utf8", newline="\n") as stream:
            for arm in ARMS:
                with tempfile.TemporaryDirectory() as tmp:
                    for row in replay(args.black.resolve(), Path(tmp), arm):
                        stream.write(json.dumps(row, separators=(",", ":")) + "\n")
                        stream.flush()
    path = args.out or Path(__file__).with_name("observations.jsonl")
    audit([json.loads(line) for line in path.read_text().splitlines()])
