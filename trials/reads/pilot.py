"""Replay the undeclared text-file regression and a subprocess boundary."""

import argparse
import io
import json
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

from somna.cli import main
from somna.sources import git
from trials.discovery.pilot import CASES

CASES_TO_RUN = ("ordinary", "traced", "declared", "child", "child-declared")
STEPS = [
    ("baseline", "value.txt", "42"),
    ("unrelated", "note.md", "note"),
    ("regression", "value.txt", "17"),
    ("repair", "value.txt", "42"),
]


def trial(folder, case):
    repo = folder / "repo"
    repo.mkdir()
    git(repo, "init", "--template=", "--object-format=sha1", "-q", "-b", "main")
    (repo / "tests").mkdir()
    code = CASES["data"][0]
    if case.startswith("child"):
        code = (
            "import subprocess, sys\n"
            "value = int(subprocess.check_output([sys.executable, '-c', "
            "\"from pathlib import Path; print(Path('value.txt').read_text())\"]))"
        )
    (repo / "tests/test_value.py").write_text(
        "import unittest\n"
        + code
        + "\nclass Test(unittest.TestCase):\n def test_value(self): self.assertEqual(value,42)\n"
    )
    spec = '[responsibilities.unit]\nrunner="unittest"\ntargets=["tests"]\n'
    if case in ("traced", "child", "child-declared"):
        spec += "trace_reads=true\n"
    if case in ("declared", "child-declared"):
        spec += 'inputs=["value.txt"]\n'
    (repo / "somna.toml").write_text(spec)
    for step, path, content in STEPS:
        (repo / path).write_text(content)
        output = io.StringIO()
        with redirect_stdout(output):
            rc = main(
                ["shadow", "--repo", str(repo), "--state-dir", str(folder / "cache"), "--json"]
            )
        yield dict(case=case, step=step, code=rc, **json.loads(output.getvalue()))


def audit(rows):
    if [(r["case"], r["step"]) for r in rows] != [
        (c, s) for c in CASES_TO_RUN for s, _, _ in STEPS
    ]:
        raise ValueError("incomplete or reordered trial")
    for case in CASES_TO_RUN:
        skipped, misses = [], []
        for row in (r for r in rows if r["case"] == case):
            step = row["step"]
            left = row["selected"]["tasks"]["unit"]
            right = row["full"]["tasks"]["unit"]
            fails = step == "regression"
            if (
                row["disagreements"]
                or row["incomplete"]
                or not right["ran"]
                or right["status"] != ("failed" if fails else "passed")
                or row["code"] != (2 if fails else 0)
                or left["fingerprint"] != right["fingerprint"]
            ):
                raise ValueError((case, step))
            if not left["ran"]:
                skipped.append(step)
            missed = not left["ran"] and left["status"] == "passed" and fails
            if row["missed"] != (["unit"] if missed else []):
                raise ValueError("inconsistent miss count")
            if missed:
                misses.append(step)
        print(case, "skipped", skipped, "missed", misses)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?")
    args = parser.parse_args()
    if args.output:
        with args.output.open("x", encoding="utf8", newline="\n") as stream:
            for name in CASES_TO_RUN:
                with tempfile.TemporaryDirectory() as tmp:
                    for record in trial(Path(tmp), name):
                        stream.write(json.dumps(record, separators=(",", ":")) + "\n")
                        stream.flush()
    path = args.output or Path(__file__).with_name("observations.jsonl")
    audit([json.loads(line) for line in path.read_text().splitlines()])
