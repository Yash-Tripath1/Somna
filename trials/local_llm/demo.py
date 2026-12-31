"""Run real Python exceptions in a disposable, controlled project."""

import argparse
import os
import subprocess
import sys
import venv
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from somna.bot import investigate
from somna.dependencies import scan_repo

PRESENT = "def render(): return 1\n"
ABSENT = "def old_api(): return 1\n"
DYNAMIC = "def __getattr__(name): raise AttributeError(f\"module '{__name__}' has no attribute '{name}'\")\n"


def replay(root, local, reverse):
    directory = root / ".venv"
    windows = os.name == "nt"
    python = directory / ("Scripts/python.exe" if windows else "bin/python")
    lib = "Lib" if windows else f"lib/python{sys.version_info.major}.{sys.version_info.minor}"
    site = directory / lib / "site-packages"
    memory = root / "demo.db"
    (root / "pyproject.toml").write_text("[project]\ndependencies=[]\n", encoding="utf8")
    log = root / "failure.log"
    args = argparse.Namespace(local=local, log=log.name, model=None)
    probes = calls = correct = tokens = first = 0
    latency = elapsed = 0.0
    print(
        "\n==", "Qwen enabled" if local else "Deterministic", "(reversed)" if reverse else "", "=="
    )
    for title, name, origin, source, installed in (
        ("missing dependency", "missing", "missing", None, None),
        ("API failure", "widget", "installed", PRESENT, ABSENT),
        ("same failure on another run", "widget", "installed", None, None),
        ("same symptom, switched origin", "widget", "workspace", ABSENT, PRESENT),
        ("fresh shadow", "other", "workspace", ABSENT, PRESENT),
        ("mirror repeat", "other", "workspace", None, None),
        ("mirror switch", "other", "installed", PRESENT, ABSENT),
        ("dynamic API", "dynamic", "unknown", DYNAMIC, DYNAMIC),
    ):
        module = "somna_fixture_" + name
        print("\n---", title, "---")
        if source:
            (root / f"{module}.py").write_text(source, encoding="utf8")
            (site / f"{module}.py").write_text(installed, encoding="utf8")
        (root / "requirements.txt").write_text(module if origin == "missing" else "# fixture\n")
        # Only the driver knows which location Python loads. Use the same call site.
        prefix = (
            "import os, sys; sys.path.insert(0, os.getcwd()); " if origin == "workspace" else ""
        )
        entry = root / "caller.py"
        entry.write_text(prefix + f"import {module}\n{module}.render()\n", encoding="utf8")
        process = subprocess.run(
            [str(python), "-I", "-B", str(entry)],
            capture_output=True,
            cwd=root,
            text=True,
            timeout=10,
            check=False,
        )
        error = process.stderr.strip().splitlines()[-1]
        if not process.returncode or module not in error:
            raise RuntimeError("fixture did not raise the expected Python exception")
        print(error)
        # Never provide the entry script, answer key or expected path to the selector.
        log.write_text(process.stderr, encoding="utf8")
        start = monotonic()
        scan = scan_repo(root)
        for issue in scan.issues:
            print("Problem:", issue)
        result = investigate(root, scan, args, database=memory, reverse=reverse)
        elapsed += monotonic() - start
        if result is None:
            if not scan.issues:
                raise RuntimeError("missing dependency was not detected")
            print("Dependency evidence sufficient. No inference.")
            continue
        probes += len(result.checks)
        calls += result.advice.status != "off"
        tokens += (result.advice.prompt_tokens or 0) + (result.advice.output_tokens or 0)
        latency += result.advice.seconds
        if origin != "unknown":
            first += bool(result.checks and result.checks[0][0] == origin)
            correct += result.suspect == origin
        print("Fixture reference:", origin, "| selected:", result.suspect or "unresolved")
    print(
        f"\nFirst check matched {first}/6 | final leads matched {correct}/6 | API files checked {probes}"
    )
    print(
        f"Model attempts {calls} | timed tokens {tokens} | inference {latency:.2f}s | investigation {elapsed:.2f}s"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rules", action="store_true", help="run deterministic control alone")
    parser.add_argument(
        "--compare", action="store_true", help="also run rules and reverse model option order"
    )
    args = parser.parse_args()
    print("Controlled examples. Only temporary fixtures are executed.")
    arms = (
        [(False, False), (True, False), (True, True)] if args.compare else [(not args.rules, False)]
    )
    for enabled, reverse in arms:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            venv.EnvBuilder(with_pip=False).create(root / ".venv")
            replay(root, enabled, reverse)


if __name__ == "__main__":
    main()
