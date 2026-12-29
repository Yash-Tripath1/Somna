"""Observe, rank, verify one check, then observe again."""

import json
import time
from pathlib import Path

from .. import tasks, workspace
from ..core import digest
from ..models import learning, predictor, review
from ..models.priority import breakdown, rank
from . import diagnosis


def add_command(commands, interval):
    cmd = commands.add_parser("agent", help="prioritize required checks and optionally run them")
    cmd.add_argument("--repo", type=Path, default=Path("."))
    cmd.add_argument("--reader", type=Path, help="absolute path to a trusted reader")
    cmd.add_argument("--state-dir", type=Path)
    cmd.add_argument("--json", action="store_true", help="one JSON object per event")
    cmd.add_argument(
        "--apply", action="store_true", help="run configured checks in a trusted checkout"
    )
    diagnosis.add_options(cmd)
    cmd.add_argument("--predict", type=Path, metavar="FILE", help="show advisory failure estimates")
    cmd.add_argument(
        "--collect", action="store_true", help="save local training examples with --apply"
    )
    cmd.add_argument("--watch", action="store_true", help="keep observing until interrupted")
    cmd.add_argument("--interval", type=interval, default=3, help="seconds between watch polls")
    cmd.add_argument(
        "--refresh-live",
        type=interval,
        metavar="SECONDS",
        help="opt in to live checks while idle (at least five seconds, requires --watch --apply)",
    )
    cmd.add_argument(
        "--max-refreshes",
        type=int,
        metavar="N",
        help="extra idle batches per session, 1 to 32, default 1",
    )


def signature(rows):
    return tuple((r["name"], r["fingerprint"], r["status"]) for r in rows)


def summary(rows, attempted, model=None):
    choices = rank(rows, attempted)
    if model:
        predictor.annotate(model, rows, choices)
    return {
        "event": "plan",
        "ready": choices,
        "blocked": {r["name"]: r["blocked"] for r in rows if r["status"] == "blocked"},
        "live": {r["name"]: r["live_reason"] for r in rows if r["live_reason"]},
        "current": [r["name"] for r in rows if r["status"] == "passed"],
        "held": [
            r["name"]
            for r in rows
            if r["name"] in attempted and r["status"] not in ("passed", "blocked")
        ],
    }


def display(event, as_json):
    if as_json:
        print(json.dumps(event, sort_keys=True), flush=True)
    elif event["event"] == "plan":
        print(
            "Ready",
            len(event["ready"]),
            " | Current",
            len(event["current"]),
            " | Blocked",
            len(event["blocked"]),
        )
        for i, choice in enumerate(event["ready"], 1):
            parts = breakdown(choice)
            print(f"  {i}. {choice['name']}   {choice['score']:g} points   {parts}")
            if "failure_estimate" in choice:
                p = choice["failure_estimate"]
                print(
                    "     Failure estimate (advisory)", "out of scope" if p is None else f"{p:.1%}"
                )
            if "regression_estimate" in choice:
                print(
                    "     Reviewed regression score (advisory)",
                    f"{choice['regression_estimate']:.1%}",
                )
        for name, reasons in event["blocked"].items():
            print("  Waiting", name, ascii(reasons))
        if event["live"]:
            print("  Valid this batch only", ", ".join(event["live"]))
        if event["held"]:
            print("  Already tried", ", ".join(event["held"]))
        print("  Current", ", ".join(event["current"]) or "-", flush=True)
    elif event["event"] == "refresh":
        print("Refreshing live checks. Extra batches remaining", event["remaining"], flush=True)
    elif event["event"] == "start":
        print("Checking", event["choice"]["name"], flush=True)
    else:
        print(event["name"], event["status"], f"{event['seconds']}s", flush=True)
        if event.get("review"):
            print("  Review", review.describe(event["review"]))
        if event.get("output"):
            print(ascii(event["output"]), flush=True)
        if event.get("triage"):
            print(diagnosis.explain(event["triage"]), flush=True)


def run(args, emit, sleep=time.sleep, clock=time.monotonic):
    if args.collect and not args.apply:
        raise ValueError("--collect requires --apply")
    delay = args.refresh_live
    remaining = args.max_refreshes if args.max_refreshes is not None else 1
    if delay is not None and (not args.watch or not args.apply or delay < 5):
        raise ValueError("--refresh-live requires --watch --apply and at least five seconds")
    if args.max_refreshes is not None and (not delay or not 1 <= remaining <= 32):
        raise ValueError("--max-refreshes requires --refresh-live and 1 to 32 batches")
    deadline = None
    triage = diagnosis.session(args)
    repo = workspace.root(args.repo)
    identity = workspace.checkout_identity(repo)
    model = predictor.read(args.predict, digest(identity)) if args.predict else None
    config = tasks.config(repo)

    def observe(batch=None):
        rows = tasks.plan(repo, args.state_dir, reader=args.reader, batch=batch)
        if workspace.checkout_identity(repo) != identity or tasks.config(repo) != config:
            raise ValueError("checkout or task configuration changed. Review and restart the agent")
        return rows

    # Hold unsuccessful checks until their inputs change. No background retry storm.
    tried = {}
    last = None
    candidate = None
    while True:
        rows = observe()
        current = signature(rows)
        refresh = (
            deadline is not None
            and remaining > 0
            and current == last
            and clock() >= deadline
            and any(r["live_reason"] and r["status"] != "blocked" for r in rows)
        )
        if args.watch and (current != candidate or (current == last and not refresh)):
            candidate = current
            sleep(args.interval)
            continue
        if refresh:
            remaining -= 1
            emit(dict(event="refresh", remaining=remaining))
        tried = {
            r["name"]: r["fingerprint"]
            for r in rows
            if tried.get(r["name"]) == r["fingerprint"]
            and r["status"] != "passed"
            and not (refresh and r["live_reason"])
        }
        batch = tasks.new_batch()
        attempted = set(tried)
        report = summary(rows, attempted, model)
        emit(report)
        while args.apply and report["ready"]:
            choice = report["ready"][0]
            name = choice["name"]
            row = next(r for r in rows if r["name"] == name)
            emit({"event": "start", "choice": choice})
            result = tasks.run_one(
                repo, args.state_dir, name, row=row, reader=args.reader, batch=batch
            )
            if args.collect:
                learning.record(args.state_dir, row, result)
            attempted.add(name)
            tried[name] = result["fingerprint"]
            emit(
                {
                    "event": "result",
                    **({"review": result["review"]} if "review" in result else {}),
                    "triage": triage.inspect(result),
                    "name": name,
                    "status": result["status"],
                    "seconds": result["seconds"],
                    "output": result["output"] if result["status"] != "passed" else "",
                }
            )
            if args.watch and result["status"] == "unstable":
                raise ValueError("inputs changed during verification. Review and restart the agent")
            rows = observe(batch)
            # Edits after a stable result are new work. Debounce again before executing it.
            if args.watch and any(
                r["name"] in attempted
                and tried[r["name"]] != r["fingerprint"]
                and r["status"] != "passed"
                for r in rows
            ):
                last = None
                break
            report = summary(rows, attempted, model)
            emit(report)
        else:
            last = signature(rows)
            # Compare idle polls with the expired view so a live check cannot spin.
            if args.watch and args.apply and report["live"]:
                cold = observe()
                last = (
                    signature(cold)
                    if all(
                        a["fingerprint"] == b["fingerprint"]
                        for a, b in zip(rows, cold, strict=True)
                    )
                    else None
                )
        if not args.watch:
            return 2 if args.apply and len(report["current"]) != len(rows) else 0
        if delay:
            # Never catch up missed intervals with a burst of requests.
            deadline = clock() + delay
        # Live passes expire between batches. Only failed attempts are held.
        tried = {
            r["name"]: tried[r["name"]]
            for r in rows
            if r["name"] in tried and r["status"] != "passed"
        }
        candidate = None
        sleep(args.interval)


def execute(args):
    try:
        return run(args, lambda event: display(event, args.json))
    except KeyboardInterrupt:
        return 0
