"""Replay Somna's historical Windows batch-file bug and a missing pytest dependency."""

import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from somna.cli import main
from somna.sources import git

FIX = "93f5fd8b9fdb6e078bdbb37f0ea8ab0c7108f11d"
WORKSPACE = "src/somna/workspace.py"

# Run the actual historical test in a separate interpreter. Toggle site packages
# only in that child. This intentionally simulates an undeclared environment input.
WRAPPER = """import os, subprocess, sys, unittest

class Historical(unittest.TestCase):
    def test_original(self):
        flags = ["-S"] if os.environ.get("SOMNA_REPLAY_NO_SITE") == "1" else []
        subprocess.run([sys.executable, "-E", "-B", *flags, "probe.py"], check=True)
"""
PROBE = """import sys
from pathlib import Path
sys.path[:0] = ["src", "tests"]
from test_workspace import test_script_permissions
test_script_permissions(Path.cwd())
"""


def run(repo, state, *, missing=False):
    output = io.StringIO()
    with patch.dict(os.environ, SOMNA_REPLAY_NO_SITE=str(int(missing))), redirect_stdout(output):
        code = main(
            ["run", "--repo", str(repo), "--state-dir", str(state), "--all", "--collect", "--json"]
        )
    if code not in (0, 2):
        raise RuntimeError("could not run historical test")
    (result,) = json.loads(output.getvalue())
    if not result["ran"] or result["status"] not in ("passed", "failed"):
        raise RuntimeError("need a fresh stable result")
    return result


def replay(base):
    repo = base / "project"
    repo.mkdir()
    git(repo, "init", "-q", "--template=", "-b", "main")
    archive = git(
        Path.cwd(), "archive", "--format=zip", FIX, "src/somna", "tests/test_workspace.py"
    )
    with ZipFile(io.BytesIO(archive)) as bundle:
        bundle.extractall(repo)
    (repo / "probe.py").write_text(PROBE)
    (repo / "runner").mkdir()
    (repo / "runner/test_original.py").write_text(WRAPPER)
    (repo / "somna.toml").write_text(
        '[responsibilities.original]\nrunner="unittest"\ntargets=["runner"]\n'
        'inputs=["src","tests","probe.py"]\ndiscovery="manual"\n'
    )
    old = git(Path.cwd(), "show", FIX + "^:" + WORKSPACE)
    source = repo / WORKSPACE
    fixed = source.read_bytes()
    results = []
    for scenario, versions, marker in (
        ("regression", [fixed, old, fixed], "working file replaced during scan"),
        ("environment", [fixed, fixed], "No module named 'pytest'"),
    ):
        state = base / scenario
        steps = []
        for i, data in enumerate(versions):
            source.write_bytes(data)
            missing = scenario == "environment" and i == 0
            result = run(repo, state, missing=missing)
            review = result.get("review", {})
            if result["status"] == "failed" and marker not in result["output"]:
                raise RuntimeError("unexpected failure: " + result["output"][-500:])
            steps.append(
                dict(
                    status=result["status"],
                    clue=review.get("clue"),
                    followup=review.get("followup"),
                    cause=review.get("cause"),
                )
            )
        expected = (
            ["passed", "failed", "passed"] if scenario == "regression" else ["failed", "passed"]
        )
        if [s["status"] for s in steps] != expected:
            raise RuntimeError(f"did not reproduce {scenario}: {steps}")
        if scenario == "environment" and steps[-1]["followup"] != "passed":
            raise RuntimeError("missing retry evidence")
        if scenario == "regression" and steps[-1]["followup"] != "restored_pass":
            raise RuntimeError("missing restoration evidence")
        results.append(dict(intervention=scenario, steps=steps))
    return results


if __name__ == "__main__":
    if os.name != "nt":
        raise SystemExit("requires Windows and a Git checkout with Somna history")
    with TemporaryDirectory() as temp:
        print(json.dumps(replay(Path(temp).resolve()), indent=2))
