"""Obtain isolated Ruff labels for the preselected first-parent histories."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from somna import budget
from somna.models.learning import vector
from trials.risk.replay import TIPS, changes, git


def labels(repo, ids):
    """Only write opaque blob names. Ignore configs and never import checked files."""
    observed = {}
    command = [
        sys.executable,
        "-I",
        "-m",
        "ruff",
        "check",
        "--isolated",
        "--no-cache",
        "--no-respect-gitignore",
        "--target-version",
        "py311",
    ]
    for start in range(0, len(ids), 250):
        batch = ids[start : start + 250]
        raw = git(repo, "cat-file", "--batch", data=("\n".join(batch) + "\n").encode())
        cursor = 0
        with TemporaryDirectory() as folder:
            root = Path(folder)
            sizes = {}
            for oid in batch:
                end = raw.index(b"\n", cursor)
                actual, kind, size = raw[cursor:end].decode().split()
                if actual != oid or kind != "blob":
                    raise ValueError("invalid Git object")
                cursor = end + 1 + int(size)
                target = root / f"file_{oid}.py"
                sizes[target.name] = target.write_bytes(raw[end + 1 : cursor])
                cursor += 1
            listing = subprocess.check_output([*command, "--show-files", "."], cwd=root, text=True)
            if {Path(p).name for p in listing.splitlines()} != sizes.keys():
                raise ValueError("incomplete Ruff inventory")
            result = subprocess.run(
                [*command, "--output-format=json", "--exit-zero", "."],
                cwd=root,
                check=True,
                capture_output=True,
            )
            # Invalid noqa comments warn on stderr but still produce complete JSON.
            for warning in result.stderr.splitlines():
                if not warning.startswith(b"warning: Invalid `# noqa` directive on file_"):
                    raise ValueError(warning[:500])
            failures = {Path(d["filename"]).name for d in json.loads(result.stdout)}
            if not failures <= sizes.keys():
                raise ValueError("unexpected diagnostic")
            for oid in batch:
                name = f"file_{oid}.py"
                observed[oid] = sizes[name], name in failures
    return observed


def examples(repo, tip):
    log = changes(repo, tip)
    ids = sorted(
        {
            oid
            for _, edits in log
            for p, mode, oid in edits
            if p.endswith(".py") and mode.startswith("100")
        }
    )
    outcomes = labels(repo, ids)
    history = {}
    for index, (commit, edits) in enumerate(log):
        rows = []
        for path, mode, oid in sorted(edits):
            if not path.endswith(".py"):
                continue
            if not mode.startswith("100"):
                history.pop(path, None)
                continue
            size, failed = outcomes[oid]
            prior = history.get(path, [])
            rows.append([oid, *vector(size, 1, 1, prior), int(failed)])
            history[path] = budget.update(prior, "failed" if failed else "passed")
        if rows:
            yield dict(commit=commit, training=index < 4 * len(log) // 5, rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    for name in TIPS:
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    if (
        subprocess.check_output([sys.executable, "-I", "-m", "ruff", "--version"]).strip()
        != b"ruff 0.17.7"
    ):
        raise ValueError("use Ruff 0.17.7")
    with args.out.open("x", encoding="utf8", newline="\n") as stream:
        for project, tip in TIPS.items():
            count = 0
            for group in examples(getattr(args, project), tip):
                stream.write(json.dumps(dict(project=project, **group), sort_keys=True) + "\n")
                count += len(group["rows"])
            print(project, count, flush=True)
        stream.write(json.dumps(dict(complete=TIPS), sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
