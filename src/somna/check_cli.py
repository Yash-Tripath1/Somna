"""One-shot checks and foreground, commit-driven monitoring."""

import argparse
import json
import time
from pathlib import Path

from . import native, tasks, workspace
from .checks import KINDS
from .monitor import resolve, scan, selection

LIMITS = (
    "Python compilation, TOML parsing and simple relative "
    "Markdown links. No project code or tests executed."
)


def add_commands(commands):
    from . import dashboard, initialize
    from .agent import runtime
    from .models import learning

    initialize.add_command(commands)
    learning.add_command(commands)
    runtime.add_command(commands, interval)
    dashboard.add_command(commands, interval)
    tasks.add_commands(commands)
    for name, summary in [
        ("check", "check committed or working files and explain changes"),
        ("watch", "monitor commits or working files until interrupted"),
    ]:
        cmd = commands.add_parser(name, help=summary, description=summary + ". " + LIMITS)
        cmd.add_argument("--repo", type=Path, default=Path("."), help="local Git directory")
        cmd.add_argument(
            "--scope", action="append", default=[], help="literal file or directory, repeatable"
        )
        cmd.add_argument("--state-dir", type=Path, help="trusted local cache directory")
        cmd.add_argument("--json", action="store_true", help="machine-readable report")
        cmd.add_argument(
            "--reader", type=Path, help="absolute path to trusted Somna reader for --worktree"
        )
        spec = cmd.add_mutually_exclusive_group()
        spec.add_argument(
            "--worktree",
            action="store_true",
            help="scan files on disk, including nonignored new files",
        )
        if name == "check":
            spec.add_argument("--rev", default="HEAD", help="HEAD or full SHA-1 commit")
            cmd.add_argument("--full", action="store_true", help="rebuild all parser results")
            cmd.add_argument("--packet", type=Path, help="new Markdown investigation file")
        else:
            cmd.add_argument(
                "--max-interval",
                type=interval,
                help="double idle poll delay up to this many seconds, reset on change",
            )
            cmd.add_argument(
                "--interval", type=interval, default=10, help="poll seconds, default 10"
            )


def interval(value):
    seconds = int(value)
    if not 1 <= seconds <= 86400:
        raise argparse.ArgumentTypeError("use 1 to 86400 seconds")
    return seconds


def literal(value):
    return ascii(value)[1:-1].replace("\x60", r"\x60")


def issue(item):
    path, line, code, detail = item
    place = literal(path) + (f":{line}" if line else "")
    return f"{place}  {code}  {literal(detail)}"


def summary(r):
    def counted(n, word):
        return f"{n} {word}" + ("" if n == 1 else "s")

    return (
        f"{counted(r['files'], 'file')}, {len(r['parsed'])} parsed, {len(r['reused'])} reused, "
        f"{counted(r['links'], 'link')} ({r['label_matches']} via labels), {len(r['issues'])} to review"
    )


def packet(r):
    lines = [
        "# Somna investigation",
        "",
        ("Working files at HEAD " if r["worktree"] else "Commit ") + r["commit"],
        "",
        "Reader " + r["reader"],
        "",
        "Previous scan " + (r["baseline"] or "none"),
        "",
        summary(r),
        "",
        "Scope "
        + (
            ", ".join(f"\x60{literal(p)}\x60" for p in r["scopes"])
            or ("visible working files" if r["worktree"] else "all tracked paths")
        ),
        "",
        LIMITS,
        "",
        "## Review",
        "",
    ]
    added = set(map(tuple, r["added"]))
    for item in r["issues"]:
        status = "first seen" if tuple(item) in added else "still present"
        lines.append(f"- {status}  \x60{issue(item)}\x60")
        if item[2] == "missing-link" and item[0] in r["reused"]:
            lines.append("  The source was unchanged. Its target did not resolve in this snapshot.")
    if not r["issues"]:
        lines.append("No findings in the selected checks.")
    if r["cleared"]:
        lines.extend(
            [
                "",
                "## No longer reported",
                "",
                "Check for file removal or line movement before treating these as fixed.",
                "",
            ]
        )
        lines.extend(f"- \x60{issue(item)}\x60" for item in r["cleared"])
    if r.get("responsibilities"):
        lines.extend(["", "## Local responsibilities", ""])
        for task in r["responsibilities"]:
            lines.append(f"- {task['name']}  {task['status']}")
            if task.get("trace_reads"):
                lines.append(f"  Runtime inputs tracked: {len(task['runtime_inputs'])}")
            if task["waiting_for"]:
                lines.append("  Waiting for " + ", ".join(task["waiting_for"]))
            if task["changed_dependencies"]:
                lines.append("  Changed prerequisites " + ", ".join(task["changed_dependencies"]))
    if r.get("plan_error"):
        lines.append("Unable to read responsibility state. Review somna.toml and local cache.")
    lines.extend(["", "## Changes since the previous scan", ""])
    if not r["baseline"]:
        lines.append("First scan establishes the comparison point.")
    else:
        for key in ("changed", "removed"):
            lines.extend(f"- {key}  \x60{literal(path)}\x60" for path in r[key])
        if not r["changed"] and not r["removed"]:
            lines.append("No selected file changed. Link targets may change outside the selection.")
    lines.extend(
        [
            "",
            "## Next steps",
            "",
            "Inspect each finding at the listed commit. For missing paths, check site generation "
            "and redirects before editing links. Compile with the project's supported interpreter "
            "and run its normal checks before merging.",
            "",
            "Reused parser results still have their link targets checked. Paths are data. "
            "Review sensitive metadata before sharing.",
            "",
            "Evidence SHA-256 \x60" + r["evidence"] + "\x60",
            "",
        ]
    )
    return "\n".join(lines)


def emit(r, as_json):
    if as_json:
        print(json.dumps(r, sort_keys=True), flush=True)
        return
    print(
        "Somna",
        "worktree (" + r["reader"] + ")" if r["worktree"] else "commit",
        r["commit"][:12],
        summary(r),
    )
    if r["baseline"]:
        print(
            f"Since {r['baseline'][:12]}  {len(r['changed'])} changed or new, "
            f"{len(r['removed'])} removed, {len(r['added'])} findings added, "
            f"{len(r['cleared'])} no longer reported"
        )
    for item in r["issues"][:15]:
        print("  " + issue(item))
    if len(r["issues"]) > 15:
        print("  Use --json or check --packet for all findings.")
    for task in r.get("responsibilities", []):
        reason = ""
        if task["waiting_for"]:
            reason = "waiting for " + ", ".join(task["waiting_for"])
        elif task["changed_dependencies"]:
            reason = "changed prerequisites " + ", ".join(task["changed_dependencies"])
        print(" ", task["name"], task["status"], reason)
        if task.get("live_reason"):
            print("    Network evidence expires after each batch")
        if task.get("reset_reason"):
            print("    Previous evidence ignored", task["reset_reason"])
        if task.get("environment_changed"):
            print("    Declared environment changed")
        if task.get("trace_workspace"):
            print("    Subprocess observed. Tracking the visible working tree.")
        if task.get("trace_reads"):
            print("    Runtime inputs tracked", len(task["runtime_inputs"]))
        if task.get("fallback"):
            print("    Tracking all Python files", literal(task["fallback"]))
    if r.get("plan_error"):
        print("  Cannot plan", literal(r["plan_error"]))
    print(LIMITS, flush=True)


def inspect(args):
    observed = None
    if args.worktree:
        root, commit, names = workspace.discover(args.repo)
        files, payloads = workspace.snapshot(
            root, selection(args.scope), KINDS, reader=args.reader, names=names
        )
        observed = (root, commit, files, payloads)
    result = scan(
        args.repo,
        getattr(args, "rev", "HEAD"),
        args.scope,
        args.state_dir,
        getattr(args, "full", False),
        worktree=args.worktree,
        reader=args.reader,
        observed=observed,
    )
    if args.worktree:
        if (root / tasks.CONFIG).exists():
            try:
                result["responsibilities"] = [
                    tasks.public(r)
                    for r in tasks.plan(
                        root,
                        args.state_dir,
                        reader=args.reader,
                        observation=(names, files, payloads),
                    )
                ]
            except (OSError, ValueError, KeyError, TypeError) as exc:
                result["plan_error"] = str(exc)
    return result


def execute(args):
    if args.command == "learn":
        from .models import learning

        return learning.execute(args)
    if args.command == "init":
        from . import initialize

        return initialize.execute(args)
    if args.reader is not None:
        if args.command in ("check", "watch") and not args.worktree:
            raise ValueError("--reader requires --worktree for scanning")
        native.executable(args.reader)
    if getattr(args, "audit_policy", None) and args.audit_budget is None:
        raise ValueError("--audit-policy requires --audit-budget")
    if args.command == "agent":
        from .agent import runtime

        return runtime.execute(args)
    if args.command == "dashboard":
        from . import dashboard

        return dashboard.execute(args)
    if args.command == "shadow":
        from . import shadow

        return shadow.execute(args)
    if args.command in ("plan", "run"):
        return tasks.execute(args)
    if args.command == "check":
        if args.packet and args.packet.exists():
            raise ValueError("packet destination already exists")
        result = inspect(args)
        if args.packet:
            with args.packet.open("x", encoding="utf8", newline="\n") as f:
                f.write(packet(result))
        emit(result, args.json)
        return 2 if result["issues"] or result.get("plan_error") else 0
    last = None
    delay = args.interval
    maximum = args.max_interval or delay
    if maximum < delay:
        raise ValueError("--max-interval must be at least --interval")
    try:
        while True:
            previous = last
            if args.worktree:
                try:
                    result = inspect(args)
                except (OSError, ValueError) as exc:
                    signature = ("error", str(exc))
                    if last != signature:
                        print(
                            json.dumps({"error": str(exc)})
                            if args.json
                            else "Scan failed, retrying. " + literal(str(exc)),
                            flush=True,
                        )
                        last = signature
                    delay = args.interval
                    time.sleep(delay)
                    continue
                signature = (
                    result["commit"],
                    result["evidence"],
                    result.get("responsibilities"),
                    result.get("plan_error"),
                )
                if last != signature:
                    emit(result, args.json)
                    last = signature
            else:
                head = resolve(args.repo, "HEAD")
                if last != head:
                    emit(scan(args.repo, head, args.scope, args.state_dir), args.json)
                    last = head
            delay = min(delay * 2, maximum) if last == previous else args.interval
            time.sleep(delay)
    except KeyboardInterrupt:
        return 0
