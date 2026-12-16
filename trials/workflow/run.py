"""Replay the frozen windows, alternating order with distinct state directories."""

import argparse
import json
import statistics
import time
from pathlib import Path

from somna.monitor import scan
from somna.sources import git

PLAN = json.loads(Path(__file__).with_name("plan.json").read_text())


def replay(project, repo, out):
    slug, head, source = PLAN["projects"][project]
    ids = (
        git(repo, "rev-list", "--first-parent", "-n", str(PLAN["count"]), head)
        .decode()
        .splitlines()[::-1]
    )
    if len(ids) != PLAN["count"] or ids[-1] != head:
        raise ValueError("incomplete repository")
    scopes = PLAN["common"] + [source]
    out.mkdir(parents=True)
    with (out / "events.jsonl").open("x", encoding="utf8", newline="\n") as stream:
        for i, commit in enumerate(ids):
            order = ["fast", "full"]
            if (project + i) % 2:
                order.reverse()
            results, ns = {}, {}
            for arm in order:
                start = time.perf_counter_ns()
                results[arm] = scan(repo, commit, scopes, out / arm, arm == "full")
                ns[arm] = time.perf_counter_ns() - start
            fast, full = results["fast"], results["full"]
            keys = (
                "evidence",
                "added",
                "cleared",
                "issues",
                "changed",
                "removed",
                "baseline",
                "files",
                "links",
            )
            mismatch = [k for k in keys if fast[k] != full[k]]
            row = dict(
                commit=commit,
                first=order[0],
                ns=ns,
                fast=len(fast["parsed"]),
                full=len(full["parsed"]),
                reused=len(fast["reused"]),
                mismatch=mismatch,
                target_only=[
                    a for a in fast["added"] if a[2] == "missing-link" and a[0] in fast["reused"]
                ],
                **{k: fast[k] for k in keys},
            )
            stream.write(json.dumps(row, sort_keys=True) + "\n")
    rows = [json.loads(line) for line in (out / "events.jsonl").read_text().splitlines()]
    summary = dict(
        project=slug,
        scans=len(rows),
        mismatches=sum(bool(r["mismatch"]) for r in rows),
        totals={k: sum(r[k] for r in rows) for k in ("fast", "full", "links", "reused")},
        seconds={k: round(sum(r["ns"][k] for r in rows) / 1e9, 4) for k in order},
        median_saved_ms=round(
            statistics.median((r["ns"]["full"] - r["ns"]["fast"]) / 1e6 for r in rows), 3
        ),
        faster=sum(r["ns"]["fast"] < r["ns"]["full"] for r in rows),
        first=rows[0]["issues"],
        last=rows[-1]["issues"],
        new=sum(len(r["added"]) for r in rows[1:]),
        cleared=sum(len(r["cleared"]) for r in rows[1:]),
        target_only=sum(len(r["target_only"]) for r in rows),
    )
    print(json.dumps(summary), flush=True)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("repos", nargs=len(PLAN["projects"]), type=Path)
    args = parser.parse_args()
    summaries = [
        replay(i, repo, args.out / PLAN["projects"][i][0].split("/")[1])
        for i, repo in enumerate(args.repos)
    ]
    (args.out / "summary.json").write_text(
        json.dumps(summaries, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    if any(s["mismatches"] for s in summaries):
        raise SystemExit(1)
