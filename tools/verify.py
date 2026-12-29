"""Run the same checks locally and on hosted runners in a trusted checkout."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ("src", "tests", "tools", "trials", "experiments/comparison")


def run(*args, env=None):
    print("+ python", *args, flush=True)
    subprocess.run([sys.executable, *args], cwd=ROOT, env=env, check=True)


def main():
    run("-m", "ruff", "check", *TARGETS)
    run("-m", "ruff", "format", "--check", *TARGETS)
    run("tools/native/build.py")
    run("tools/native/build.py", "--dashboard")
    suffix = ".exe" if os.name == "nt" else ""
    env = os.environ.copy()
    for key, name in (("READER", "somna-reader"), ("UI", "somna-ui")):
        env[f"SOMNA_TEST_{key}"] = str((ROOT / "dist" / (name + suffix)).resolve(strict=True))
    run("-m", "pytest", "-q", "-W", "error", env=env)
    run("trials/triage/probe.py", "--verify")
    with TemporaryDirectory() as temp:
        bundle = Path(temp) / "somna.pyz"
        run("tools/portable.py", bundle)
        run("-I", "-S", bundle, "check", "--worktree", "--state-dir", Path(temp) / "state")


if __name__ == "__main__":
    main()
