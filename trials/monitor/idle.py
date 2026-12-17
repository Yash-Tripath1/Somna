"""Observe real idle watch loops for equal windows, truncating only the final sleep."""

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from probe import BASE, evidence, git, load_cli

WINDOW = 20


def observe(cli, base, state, maximum, reference):
    opts = argparse.Namespace(
        command="watch",
        repo=base,
        worktree=True,
        scope=[],
        reader=None,
        state_dir=state,
        json=True,
        interval=2,
        max_interval=maximum,
    )
    inspect = cli.inspect
    if evidence(inspect(opts)) != reference:
        raise RuntimeError("warm-up evidence differs")
    polls = []

    def timed(args):
        start = time.perf_counter()
        if start >= deadline:
            raise KeyboardInterrupt
        report = inspect(args)
        end = time.perf_counter()
        if evidence(report) != reference or report["parsed"]:
            raise RuntimeError("changed scan during idle watch")
        polls.append(round((end - start) * 1000, 3))
        return report

    def sleep(seconds):
        remaining = deadline - time.perf_counter()
        time.sleep(max(0, min(seconds, remaining)))

    with (
        patch.object(cli, "inspect", timed),
        patch.object(cli, "time", argparse.Namespace(sleep=sleep)),
        patch.object(cli, "emit") as emit,
    ):
        deadline = time.perf_counter() + WINDOW
        cli.execute(opts)
        if emit.call_count != 1 or not polls:
            raise RuntimeError("expected one stable observation")
    return dict(poll_ms=polls, total_ms=round(sum(polls), 3))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    base = args.base.resolve()
    if (
        git(base, "rev-parse", "HEAD") != BASE
        or git(base, "status", "--porcelain")
        or git(".", "status", "--porcelain", "--", "src")
    ):
        parser.error("use clean sources and a trusted 0.7.0 checkout")
    old = load_cli(base / "src", "old")
    new = load_cli(Path.cwd() / "src", "new")
    data = dict(base=BASE, candidate=git(".", "rev-parse", "HEAD"), window_seconds=WINDOW)
    with tempfile.TemporaryDirectory() as temp:
        state = Path(temp)
        reference = evidence(
            old.inspect(
                argparse.Namespace(
                    repo=base, worktree=True, scope=[], reader=None, state_dir=state / "reference"
                )
            )
        )
        for name, cli, limit in [("before", old, None), ("after", new, None), ("backoff", new, 15)]:
            data[name] = observe(cli, base, state / name, limit, reference)
    with args.output.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(data, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
