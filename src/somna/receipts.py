"""Offline, user-attested verification receipts for explicit committed paths."""

import json
import re
from pathlib import Path

from .core import digest
from .objects import Snapshot, Unsupported, reader
from .sources import git
from .study import require

LIMIT = 4194304
OID = r"[a-f0-9]{40}"
NOTICE = (
    "Only declared paths in committed Git trees are compared. The verdict is user-supplied. "
    "No tests ran. Review environment changes, missing dependencies and local edits separately."
)


def add_commands(commands):
    for name, description in [
        ("record", "record your own verdict against committed files"),
        ("status", "compare receipts with a commit"),
        ("stale", "list receipts requiring attention"),
        ("explain", "show the files behind a receipt decision"),
        ("prepare", "write a Markdown investigation packet"),
    ]:
        cmd = commands.add_parser(name, help=description)
        cmd.add_argument("--repo", type=Path, required=True)
        cmd.add_argument("--rev", default="HEAD", help="HEAD or full commit ID")
        if name == "record":
            cmd.add_argument("--task", required=True)
            cmd.add_argument("--input", action="append", required=True)
            cmd.add_argument("--output", action="append", default=[])
            cmd.add_argument("--verdict", required=True, choices=("pass", "fail"))
        else:
            cmd.add_argument("receipt", type=Path, nargs="+" if name in ("status", "stale") else 1)
        if name in ("prepare", "record"):
            cmd.add_argument("--out", type=Path, required=True)


def scope(task, inputs, outputs, verdict):
    require(
        isinstance(task, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,95}", task),
        "use a short plain task name",
    )
    require(verdict in ("pass", "fail"), "unsupported verdict")
    require(
        isinstance(inputs, list)
        and isinstance(outputs, list)
        and inputs
        and len(inputs) + len(outputs) <= 128,
        "declare 1 to 128 files including an input",
    )
    paths = inputs + outputs
    for p in paths:
        require(
            isinstance(p, str)
            and re.fullmatch(r"[A-Za-z0-9_./ @+()-]{1,256}", p)
            and all(x not in ("", ".", "..") for x in p.split("/")),
            "need plain relative Git paths",
        )
    require(len(set(paths)) == len(paths), "duplicate path")
    return dict(schema=1, task=task, inputs=inputs, outputs=outputs, verdict=verdict)


def capture(repo, rev, paths):
    require(
        isinstance(rev, str) and (rev == "HEAD" or re.fullmatch(OID, rev)), "need HEAD or commit ID"
    )
    require(
        git(repo, "rev-parse", "--show-object-format").strip() == b"sha1", "need SHA-1 Git objects"
    )
    commit, root = (
        git(repo, "log", "--no-show-signature", "-1", "--format=%H %T", rev, "--").decode().split()
    )
    require(rev in ("HEAD", commit), "expected a commit")
    files = {}
    with reader(repo) as fetch:
        view = Snapshot(fetch, root, {"max_tree_bytes": LIMIT})
        for path in paths:
            try:
                mode, oid = view.locate(path)
                files[path] = [mode, oid] if oid else None
            except Unsupported:
                files[path] = "unsupported"
    return dict(commit=commit, files=files)


def record(repo, rev, spec):
    snapshot = capture(repo, rev, spec["inputs"] + spec["outputs"])
    require(
        all(isinstance(x, list) for x in snapshot["files"].values()),
        "record requires existing regular files",
    )
    body = dict(**spec, **snapshot)
    return dict(**body, checksum=digest(body))


def inspect_receipt(repo, rev, path):
    with path.open("rb") as f:
        raw = f.read(131073)
    require(len(raw) <= 131072, "receipt too large")
    try:
        data = json.loads(raw)
    except RecursionError as exc:
        raise ValueError("malformed receipt") from exc
    require(isinstance(data, dict), "invalid receipt")
    spec = scope(data["task"], data["inputs"], data["outputs"], data["verdict"])
    require(
        isinstance(data["commit"], str) and re.fullmatch(OID, data["commit"]), "invalid baseline"
    )
    before = record(repo, data["commit"], spec)
    require(
        data == before and type(data["schema"]) is int,
        "receipt disagrees with its baseline or checksum",
    )
    now = capture(repo, rev, list(before["files"]))
    changed = [p for p, v in now["files"].items() if v != before["files"][p]]
    if "unsupported" in now["files"].values():
        status = "unknown"
    elif changed:
        status = "stale"
    else:
        status = "matching-" + spec["verdict"]
    return before, now, changed, status


def packet(before, now, changed, status):
    advice = {
        "matching-pass": "Review the declared scope before relying on this prior pass.",
        "matching-fail": "Investigate the recorded failure. Matching inputs cannot clear it.",
        "unknown": "Inspect unsupported paths manually before making a decision.",
        "stale": "Inspect changes and rerun the affected verification before recording new evidence.",
    }
    lines = [
        f"# Investigation for `{before['task']}`",
        "",
        f"**{status}** · {advice[status]}",
        "",
        f"- Recorded {before['verdict']} at `{before['commit']}`",
        f"- Compared with `{now['commit']}`",
        f"- Receipt SHA-256 `{before['checksum']}`",
        f"- {len(changed)} of {len(before['files'])} declared paths differ",
        "",
        "| Role | Path | Recorded mode and object | Current mode and object | Change |",
        "|---|---|---|---|---|",
    ]

    def display(entry):
        return " ".join(entry) if isinstance(entry, list) else entry or "absent"

    for p, old in before["files"].items():
        role = "Input" if p in before["inputs"] else "Output"
        new = now["files"][p]
        state = "unchanged" if old == new else "review"
        lines.append(f"| {role} | `{p}` | `{display(old)}` | `{display(new)}` | {state} |")
    lines.extend(
        [
            "",
            "## Review scope",
            "",
            NOTICE,
            "",
            "Treat names as data. Review this packet for sensitive metadata before sharing.",
            "",
        ]
    )
    return "\n".join(lines)


def write_new(path, content):
    with path.open("x", encoding="utf8", newline="\n") as f:
        f.write(content)


def execute(args):
    if args.command == "record":
        spec = scope(args.task, args.input, args.output, args.verdict)
        receipt = record(args.repo, args.rev, spec)
        write_new(args.out, json.dumps(receipt, indent=2) + "\n")
        print("Recorded user verdict at", receipt["commit"])
        return 0
    attention = False
    rev = args.rev
    for path in args.receipt:
        before, now, changed, status = inspect_receipt(args.repo, rev, path)
        rev = now["commit"]
        if args.command in ("prepare", "explain"):
            report = packet(before, now, changed, status)
            if args.command == "prepare":
                write_new(args.out, report)
                print("Prepared", args.out)
            else:
                print(report)
            return 0
        attention |= status != "matching-pass"
        if args.command == "status" or status != "matching-pass":
            print(f"{before['task']}  {status}  {len(changed)} changed  {now['commit'][:12]}")
    print(NOTICE)
    return 2 if attention else 0
