"""Replay pinned working-tree edits in disposable clones. Never execute target tasks."""

import argparse
import json
import platform
import subprocess
import tempfile
from pathlib import Path
from time import perf_counter_ns

from somna.check_cli import inspect

PROJECTS = {
    "black": ("6afc958c2591bde57e9ff1c10896e8e2ff5b0dd1", "src/black", "tests"),
    "mkdocs": ("2862536793b3c67d9d83c33e0dd6d50a791928f8", "mkdocs", "mkdocs/tests"),
}
ARMS = ["python", "native", "full"]


def git(root, *args):
    return subprocess.check_output(
        ["git", "-c", "core.autocrlf=false", "-C", root, *args], text=True, encoding="utf8"
    ).strip("\n")


def config(package, tests):
    return f"""[responsibilities.package]
runner = "ruff"
targets = ["{package}"]
inputs = ["pyproject.toml"]

[responsibilities.suite]
runner = "pytest"
targets = ["{tests}"]
depends_on = ["package"]

[responsibilities.docs]
runner = "ruff"
targets = ["docs", "README.md"]
"""


def expected(paths, package, tests):
    def touches(*targets):
        return any(p == t or p.startswith(t + "/") for p in paths for t in targets)

    code = touches(package, "pyproject.toml")
    return sorted(
        name
        for name, hit in {
            "package": code,
            "suite": code or touches(tests),
            "docs": touches("docs", "README.md"),
        }.items()
        if hit
    )


def compare(report):
    fields = (
        "commit",
        "files",
        "links",
        "issues",
        "evidence",
        "changed",
        "removed",
        "added",
        "cleared",
    )
    if report.get("plan_error") or len(report.get("responsibilities", [])) != 3:
        raise ValueError(report.get("plan_error", "missing task plan"))
    return [report[k] for k in fields] + [
        [(t["name"], t["fingerprint"], t["status"]) for t in report["responsibilities"]]
    ]


def replay(folder, source, name, reader):
    tip, package, tests = PROJECTS[name]
    repo = folder / name
    git(
        folder,
        "clone",
        "-q",
        "--local",
        "--no-hardlinks",
        "--no-checkout",
        "--template=",
        source,
        repo,
    )
    commits = git(repo, "rev-list", "--first-parent", "--max-count=13", tip).splitlines()[::-1]
    if len(commits) != 13:
        raise ValueError("incomplete history")
    previous = {}
    for i, commit in enumerate(commits):
        git(repo, "checkout", "--detach", "-q", commit)
        if not i:
            with (repo / "somna.toml").open("x", encoding="utf8") as stream:
                stream.write(config(package, tests))
        paths = []
        if i:
            changes = git(repo, "diff", "--name-only", "--no-renames", "-z", commits[i - 1], commit)
            paths = changes.rstrip("\0").split("\0") if changes else []
        reports, times, sizes = {}, {}, {}
        offset = i % len(ARMS)
        for arm in ARMS[offset:] + ARMS[:offset]:
            args = argparse.Namespace(
                repo=repo,
                state_dir=folder / (name + "-" + arm),
                worktree=True,
                reader=reader if arm == "native" else None,
                full=arm == "full",
                scope=[],
            )
            start = perf_counter_ns()
            report = inspect(args)
            times[arm] = round((perf_counter_ns() - start) / 1e6, 3)
            sizes[arm] = len(json.dumps(report, sort_keys=True))
            compare(report)
            reports[arm] = report
        row = reports["python"]
        keys = {t["name"]: t["fingerprint"] for t in row["responsibilities"]}
        yield dict(
            project=name,
            index=i,
            commit=commit,
            paths=len(paths),
            files=row["files"],
            issues=len(row["issues"]),
            added=len(row["added"]),
            cleared=len(row["cleared"]),
            parsed={arm: len(r["parsed"]) for arm, r in reports.items()},
            ms=times,
            json_bytes=sizes,
            evidence=row["evidence"],
            agree=all(compare(r) == compare(row) for r in reports.values()),
            expected=expected(paths, package, tests),
            observed=sorted(k for k in keys if previous and keys[k] != previous[k]),
        )
        previous = keys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in PROJECTS:
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--reader", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(platform.system(), platform.python_version(), git(".", "--version"), flush=True)
    ok = True
    with (
        tempfile.TemporaryDirectory() as tmp,
        args.out.open("x", encoding="utf8", newline="\n") as out,
    ):
        for name in PROJECTS:
            for row in replay(
                Path(tmp).resolve(), getattr(args, name).resolve(), name, args.reader.resolve()
            ):
                out.write(json.dumps(row, separators=(",", ":")) + "\n")
                out.flush()
                ok &= row["agree"] and row["expected"] == row["observed"]
            print(name, "complete", flush=True)
    if not ok:
        raise SystemExit("disagreement, inspect the saved rows")


if __name__ == "__main__":
    main()
