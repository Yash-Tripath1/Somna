"""Compare warm checks on a trusted, fixed Somna 0.7.0 checkout."""

import argparse
import importlib
import importlib.util
import json
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from statistics import median
from unittest.mock import patch

BASE = "0a709ecd12218d0d4e2db65c1cf4ceba9cb7ea95"
ENTRY = (
    "import sys; sys.path.insert(0, sys.argv.pop(1)); from somna.cli import main; sys.exit(main())"
)


def load_cli(src, name):
    spec = importlib.util.spec_from_file_location(name, src / "somna/__init__.py")
    package = importlib.util.module_from_spec(spec)
    sys.modules[name] = package
    spec.loader.exec_module(package)
    return importlib.import_module(name + ".check_cli")


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()


def evidence(report):
    if report.get("plan_error") or len(report.get("responsibilities", [])) != 3:
        raise ValueError("expected three task plans")
    return {
        "scan": [report[k] for k in ("commit", "evidence", "files", "links", "issues")],
        "tasks": [
            [r[k] for k in ("name", "status", "fingerprint")] for r in report["responsibilities"]
        ],
    }


def measure(base, current, state, reader):
    sources = {"before": base / "src", "after": current / "src"}
    arms = list(sources)
    modules = {arm: load_cli(src, arm) for arm, src in sources.items()}
    options = {
        arm: argparse.Namespace(
            repo=base, worktree=True, scope=[], reader=reader, state_dir=state / arm
        )
        for arm in arms
    }

    def poll(arm):
        return modules[arm].inspect(options[arm])

    def check(arm):
        cmd = [
            sys.executable,
            "-I",
            "-B",
            "-c",
            ENTRY,
            sources[arm],
            "check",
            "--worktree",
            "--repo",
            base,
            "--state-dir",
            state / arm,
            "--json",
        ]
        if reader:
            cmd.extend(["--reader", reader])
        return subprocess.check_output(cmd)

    reference = evidence(poll("before"))
    output = {}
    for arm in arms:
        ws = modules[arm].workspace
        with (
            patch("subprocess.run", wraps=subprocess.run) as run,
            patch.object(ws, "read_file", wraps=ws.read_file) as reads,
        ):
            report = poll(arm)
        if evidence(report) != reference:
            raise ValueError("instrumented observations differ")
        output[arm] = {"git": sum(c.args[0][0] == "git" for c in run.call_args_list)}
        if not reader:
            output[arm].update(
                guarded_reads=reads.call_count,
                distinct=len({c.args[1] for c in reads.call_args_list}),
            )

    for func in (poll, check):
        rows = []
        for i in range(-1, 6):
            row = {}
            for arm in arms if i % 2 == 0 else arms[::-1]:
                start = time.perf_counter_ns()
                result = func(arm)
                row[arm] = round((time.perf_counter_ns() - start) / 1e6, 3)
                report = json.loads(result) if func is check else result
                if evidence(report) != reference or report["parsed"]:
                    raise ValueError("different evidence or cold scan")
            if i >= 0:
                rows.append(row)
        output[func.__name__] = {
            "ms": rows,
            "median_ms": {arm: median(r[arm] for r in rows) for arm in arms},
            "faster_pairs": sum(r["after"] < r["before"] for r in rows),
        }
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reader", type=Path)
    args = parser.parse_args()
    base = args.base.resolve()
    current = Path.cwd()
    if git(base, "rev-parse", "HEAD") != BASE or git(base, "status", "--porcelain"):
        parser.error("use a clean trusted 0.7.0 clone")
    if git(current, "status", "--porcelain", "--", "src"):
        parser.error("commit changes to src before measuring")
    sys.dont_write_bytecode = True
    data = dict(
        base=BASE,
        candidate=git(current, "rev-parse", "HEAD"),
        python=platform.python_version(),
        platform=platform.system(),
        git=git(base, "--version"),
    )
    with tempfile.TemporaryDirectory() as temp:
        data["python_reader"] = measure(base, current, Path(temp) / "python", None)
        if args.reader:
            data["native_reader"] = measure(
                base, current, Path(temp) / "native", args.reader.resolve()
            )
    if git(base, "status", "--porcelain") or git(base, "rev-parse", "HEAD") != BASE:
        raise ValueError("target changed")
    with args.output.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(data, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
