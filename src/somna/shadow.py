"""Compare normal task selection with an unconditional rerun in a trusted checkout."""

import json
from time import perf_counter

from . import tasks, workspace


def arm(args, force):
    start = perf_counter()
    repo = workspace.root(args.repo)
    rows = tasks.plan(repo, args.state_dir, reader=args.reader)
    results = {}
    for item in tasks.run_rows(
        repo,
        args.state_dir,
        rows,
        force,
        args.reader,
        audit_budget=None if force else args.audit_budget,
        audit_policy=args.audit_policy or "oldest",
    ):
        results[item["name"]] = {
            k: item[k]
            for k in (
                "status",
                "ran",
                "fingerprint",
                "seconds",
                "decision",
                "risk_score",
                "recent_failures",
                "recent_checks",
                "estimate_seconds",
                "cost_seconds",
                "cost_samples",
                "audit_remaining_seconds",
                "exit_code",
                "blocked",
                "live_reason",
                "trace_reads",
                "trace_workspace",
                "runtime_inputs",
            )
            if k in item
        }
    return {"seconds": round(perf_counter() - start, 6), "tasks": results}


def compare(selected, full, final):
    a, b = selected["tasks"], full["tasks"]
    missed, disagreements, incomplete = [], [], []
    for name in sorted(a.keys() | b.keys() | final.keys()):
        left, right = a.get(name), b.get(name)
        if (
            not left
            or not right
            or not right["ran"]
            or left["fingerprint"] != right["fingerprint"]
            or final.get(name) != right["fingerprint"]
            or left["status"] not in {"passed", "failed"}
            or right["status"] not in {"passed", "failed"}
        ):
            incomplete.append(name)
        elif left["status"] != right["status"]:
            if not left["ran"] and right["status"] == "failed":
                missed.append(name)
            else:
                disagreements.append(name)
    return {
        "schema": "shadow/1",
        "selected": selected,
        "full": full,
        "missed": missed,
        "disagreements": disagreements,
        "incomplete": incomplete,
        "saved_seconds": None if incomplete else round(full["seconds"] - selected["seconds"], 6),
    }


def execute(args):
    selected = arm(args, False)
    # Forcing supersedes earlier passes, including a cached pass contradicted here.
    full = arm(args, True)
    final = tasks.plan(workspace.root(args.repo), args.state_dir, reader=args.reader)
    report = compare(selected, full, {r["name"]: r["fingerprint"] for r in final})
    report["reader"] = "native" if args.reader else "python"
    if args.audit_budget is not None:
        report["audit_policy"] = args.audit_policy or "oldest"
        report["audit_budget_seconds"] = args.audit_budget
        report["audit_seconds"] = round(
            sum(r["cost_seconds"] for r in selected["tasks"].values() if r["decision"] == "audit"),
            6,
        )
    if args.json:
        print(json.dumps(report, sort_keys=True))
    else:
        print(f"Selected {selected['seconds']:.3f}s   Forced {full['seconds']:.3f}s")
        for name in sorted(selected["tasks"].keys() | full["tasks"].keys()):
            left = selected["tasks"].get(name, {})
            right = full["tasks"].get(name, {})
            reused = left.get("status") == "passed" and not left["ran"]
            print(
                name,
                left.get("decision", ""),
                "reused" if reused else left.get("status", "absent"),
                "->",
                right.get("status", "absent"),
            )
        for key in ("missed", "disagreements", "incomplete"):
            if report[key]:
                print(key, ", ".join(report[key]))
        if args.audit_budget is not None:
            print(
                f"Optional rechecks {report['audit_seconds']:.3f}s against {args.audit_budget:g}s budget"
            )
        if report["saved_seconds"] is not None:
            print(f"Forced minus selected {report['saved_seconds']:+.3f}s. Shadow ran both.")
    if report["incomplete"]:
        return 1
    return (
        0
        if all(
            r["status"] == "passed" for group in (selected, full) for r in group["tasks"].values()
        )
        else 2
    )
