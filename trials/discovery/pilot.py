"""Run from the checkout root with python -m trials.discovery.pilot OUTPUT."""

import argparse
import io
import json
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

from somna.cli import main
from somna.sources import git
from somna.tasks import plan
from trials.shadow.controls import trial

CASES = {
    "dynamic": ("import importlib\nvalue = importlib.import_module('app').X", "app.py", "X = "),
    "data": (
        "from pathlib import Path\nvalue = int(Path('value.txt').read_text())",
        "value.txt",
        "",
    ),
}


def boundary(folder, case):
    code, filename, prefix = CASES[case.split("-")[0]]
    repo = folder / "project"
    repo.mkdir()
    git(repo, "init", "--template=", "--object-format=sha1", "-q", "-b", "main")
    (repo / "tests").mkdir()
    (repo / "tests/test_value.py").write_text(
        "import unittest\n"
        + code
        + "\nclass Test(unittest.TestCase):\n def test_value(self): self.assertEqual(value,42)\n"
    )
    (repo / "somna.toml").write_text(
        '[responsibilities.unit]\nrunner="unittest"\ntargets=["tests"]\n'
        + ('inputs=["value.txt"]\n' if case == "data-declared" else "")
    )
    state = folder / "state"
    for step, value in [("baseline", "42"), ("regression", "17")]:
        (repo / filename).write_text(prefix + value)
        before = plan(repo, state)[0]
        stream = io.StringIO()
        with redirect_stdout(stream):
            rc = main(["shadow", "--repo", str(repo), "--state-dir", str(state), "--json"])
        yield dict(
            case=case,
            step=step,
            code=rc,
            discovered=before["discovered"],
            fallback=before["fallback"],
            **json.loads(stream.getvalue()),
        )


def cases():
    for declared in (True, False):
        with tempfile.TemporaryDirectory() as tmp:
            for row in trial(Path(tmp), declared):
                yield dict(case="declared" if declared else "omitted", **row)
    for case in ("dynamic", "data", "data-declared"):
        with tempfile.TemporaryDirectory() as tmp:
            yield from boundary(Path(tmp), case)


def audit(rows):
    for case in ("declared", "omitted", "dynamic", "data", "data-declared"):
        group = [r for r in rows if r["case"] == case]
        failing = [r["step"] for r in group if r["full"]["tasks"]["unit"]["status"] == "failed"]
        expected = (
            ["source regression", "test regression"]
            if case in ("declared", "omitted")
            else ["regression"]
        )
        if (
            len(group) != (6 if len(expected) == 2 else 2)
            or failing != expected
            or any(r["incomplete"] or r["disagreements"] for r in group)
        ):
            raise ValueError(f"inspect {case}")
        print(
            case,
            "failed references",
            len(failing),
            "skipped",
            [r["step"] for r in group if not r["selected"]["tasks"]["unit"]["ran"]],
            "missed",
            [r["step"] for r in group if r["missed"]],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?")
    args = parser.parse_args()
    if args.output:
        with args.output.open("x", encoding="utf8", newline="\n") as out:
            for row in cases():
                out.write(json.dumps(row, separators=(",", ":")) + "\n")
                out.flush()
    path = args.output or Path(__file__).with_name("observations.jsonl")
    audit([json.loads(line) for line in path.read_text().splitlines()])
