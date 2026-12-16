"""One-shot checks and foreground, commit-driven monitoring."""

import argparse
import json
import time
from pathlib import Path

from .monitor import resolve, scan

LIMITS = (
    "Python compilation, TOML parsing and simple relative "
    "Markdown links. No project code or tests executed."
)


def add_commands(commands):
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
        "Previous scan " + (r["baseline"] or "none"),
        "",
        summary(r),
        "",
        "Scope " + (", ".join(f"\x60{literal(p)}\x60" for p in r["scopes"]) or "all tracked paths"),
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
    print("Somna", "worktree" if r["worktree"] else "commit", r["commit"][:12], summary(r))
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
    print(LIMITS, flush=True)


def execute(args):
    if args.command == "check":
        if args.packet and args.packet.exists():
            raise ValueError("packet destination already exists")
        result = scan(
            args.repo, args.rev, args.scope, args.state_dir, args.full, worktree=args.worktree
        )
        if args.packet:
            with args.packet.open("x", encoding="utf8", newline="\n") as f:
                f.write(packet(result))
        emit(result, args.json)
        return 2 if result["issues"] else 0
    last = None
    try:
        while True:
            if args.worktree:
                result = scan(args.repo, "HEAD", args.scope, args.state_dir, worktree=True)
                signature = (result["commit"], result["evidence"])
                if last != signature:
                    emit(result, args.json)
                    last = signature
            else:
                head = resolve(args.repo, "HEAD")
                if last != head:
                    emit(scan(args.repo, head, args.scope, args.state_dir), args.json)
                    last = head
            time.sleep(args.interval)
    except KeyboardInterrupt:
        return 0
