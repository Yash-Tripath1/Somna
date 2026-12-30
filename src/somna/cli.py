"""Command line entry point."""

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from subprocess import TimeoutExpired

import yaml

from .config import DEFAULT, read_config
from .contract import observe
from .policies import REGISTRY
from .sources import history, read_inputs
from .study import run, validate


def parser():
    p = argparse.ArgumentParser(
        prog="somna", description="Check Git snapshots, track evidence and replay histories."
    )
    commands = p.add_subparsers(dest="command", required=True)
    from . import check_cli

    check_cli.add_commands(commands)
    from .investigate import add_command

    add_command(commands)
    from .bot import configure

    configure(commands.add_parser("bot", help="check Python dependencies and triage a failure log"))
    compare = commands.add_parser("compare", help="run the frozen Git baseline study")
    compare.add_argument("project", choices=["black", "pipx"])
    compare.add_argument("--repo", type=Path, required=True)
    compare.add_argument("--out", type=Path, required=True)
    from .receipts import add_commands

    add_commands(commands)
    entry = commands.add_parser(
        "entry", help="run Batch 03 from a checkout, using only local Git objects"
    )
    source = entry.add_mutually_exclusive_group(required=True)
    source.add_argument("--repo", type=Path, help="full clone containing the pinned history")
    source.add_argument("--fixture", action="store_true", help="use the hand-labeled challenge")
    entry.add_argument("--out", type=Path, required=True)
    memory = commands.add_parser(
        "memory", help="run the frozen Batch 02 memory study from a checkout"
    )
    memory.add_argument(
        "--inputs", type=Path, help="reuse frozen inputs.jsonl instead of rebuilding Git traces"
    )
    memory.add_argument("--out", type=Path, required=True)
    demo = commands.add_parser("demo", help="create an offline example repository and report")
    demo.add_argument("--out", type=Path, help="new directory (default: unique local directory)")
    for name, description in (
        ("inspect", "describe the first-parent window"),
        ("replay", "route a local history; no labels by default"),
    ):
        cmd = commands.add_parser(name, help=description)
        cmd.add_argument("--repo", type=Path, required=True)
        cmd.add_argument("--limit", type=int, default=100, help="most recent first-parent commits")
        if name == "replay":
            cmd.add_argument("--policy", choices=list(REGISTRY), required=True)
            cmd.add_argument(
                "--checker",
                choices=["contract_consistency"],
                help="opt into contract checks and exhaustive evaluation",
            )
            cmd.add_argument("--budget", type=int, help="per-policy check limit")
            cmd.add_argument(
                "--cache-capacity",
                type=int,
                default=4,
                help="passing keys retained by bounded_cache",
            )
            cmd.add_argument("--out", type=Path)
    exp = commands.add_parser("experiment", help="run a paired synthetic study").add_subparsers(
        dest="operation", required=True
    )
    cmd = exp.add_parser("run")
    cmd.add_argument("config", type=Path)
    cmd.add_argument("--out", required=True, type=Path)
    for name, description in (
        ("report", "show a verified report and optionally export its standalone HTML"),
        ("validate", "reconstruct decisions, ledger and scores"),
    ):
        cmd = commands.add_parser(name, help=description)
        cmd.add_argument("directory", type=Path)
        cmd.add_argument(
            "--repo", type=Path, help="local clone for independent Batch 03 verification"
        )
        if name == "report":
            cmd.add_argument("--out", type=Path, help="copy to a new HTML file")
    return p


def show(root):
    rows = json.loads((root / "summary.json").read_text())
    print("Policy           Runs   Checks   Detected/eligible   Median delay")
    for row in rows:
        d = "NA" if row["eligible"] is None else f"{row['detected']}/{row['eligible']}"
        wait = row["delay"] if row["delay"] is not None else "NA"
        print(f"{row['policy']:<15} {row['runs']:>5} {row['checks']:>8} {d:>19} {wait:>14}")
    print("Report:", (root / "report.html").resolve())


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        match args.command:
            case "bot":
                from .bot import execute

                return execute(args)
            case "investigate":
                from .investigate import execute

                return execute(args)
            case (
                "init"
                | "learn"
                | "agent"
                | "dashboard"
                | "check"
                | "watch"
                | "plan"
                | "run"
                | "shadow"
            ):
                from .check_cli import execute

                return execute(args)
            case "record" | "status" | "explain" | "prepare" | "stale":
                from .receipts import execute

                return execute(args)
            case "compare":
                from .comparison import PLAN, compare

                result = compare(args.repo, json.loads(PLAN.read_text()), args.project, args.out)
                print(json.dumps(result, indent=2))
                return 0
            case "entry":
                from .entry_report import run_entry

                m = run_entry(args.repo, args.out)
                print("Audited", m["logical_hash"])
                print("Report:", (args.out / "report.html").resolve())
                return 0
            case "memory":
                from .memory_report import run_memory

                m = run_memory(Path("experiments/batch_02"), args.inputs, args.out)
                print("Audited", m["logical_hash"])
                print("Report:", (args.out / "report.html").resolve())
                return 0
            case "demo":
                if args.out:
                    args.out.mkdir(parents=True)
                    base = args.out
                else:
                    base = Path(tempfile.mkdtemp(dir=".", prefix="somna-demo-"))
                repo = base / "example-repo"
                root = base / "pilot"
                run({**DEFAULT, "seeds": [11], "commits": 20}, root, example=repo)
                print(f'somna inspect --repo "{repo.resolve()}"')
                print(
                    f'somna replay --repo "{repo.resolve()}" --policy dependency --checker contract_consistency'
                )
            case "inspect":
                trace = history(args.repo, limit=args.limit)
                head = trace.events[-1]
                o = observe(head, read_inputs(args.repo, head.snapshot))
                print(
                    json.dumps(
                        dict(
                            **trace.scope(),
                            head_contract_complete=o.complete,
                            unsupported="Only README.md somna-example and UTF-8 JSON modules are checked. Binary, symlink and malformed inputs cannot establish a pass. No builds or tests run.",
                        ),
                        indent=2,
                    )
                )
                return 0
            case "replay":
                if args.budget is not None and not args.checker:
                    raise ValueError("--budget requires a checker to settle charges")
                if not args.checker:
                    print("Decision only. No checks executed or labels inferred.")
                root = args.out or Path(tempfile.mkdtemp(dir=".", prefix="somna-replay-")) / "run"
                run(
                    {
                        **DEFAULT,
                        "source": "local_git",
                        "checker": args.checker,
                        "seeds": [11],
                        "commits": args.limit,
                        "policies": [args.policy],
                        "cache_capacity": args.cache_capacity,
                        "budget": {"unit": "check", "limit": args.budget},
                    },
                    root,
                    repo=args.repo,
                )
            case "experiment":
                root = args.out
                run(read_config(args.config), root)
            case "report" | "validate":
                root = args.directory
                if (root / "comparison.json").is_file():
                    from .comparison import PLAN, verify

                    if args.command != "validate" or args.repo is None:
                        raise ValueError("use somna validate DIRECTORY --repo CLONE for this study")
                    print(
                        "Validated",
                        verify(args.repo, json.loads(PLAN.read_text()), root)["logical_hash"],
                    )
                    return 0
                memory_run = (root / "measurement.json").exists()
                if memory_run:
                    if (root / "source.json").exists():
                        from .entry_report import validate_entry

                        m = validate_entry(root, args.repo)
                    else:
                        from .memory_report import validate_memory

                        m = validate_memory(root)
                else:
                    m = validate(root)
                if args.command == "validate":
                    print("Validated", m["logical_hash"])
                    return 0
                if args.out:
                    with (root / "report.html").open("rb") as original, args.out.open("xb") as dest:
                        shutil.copyfileobj(original, dest)
                if memory_run:
                    print("Report:", (root / "report.html").resolve())
                    return 0
        show(root)
        print(f'somna validate "{root.resolve()}"')
        return 0
    except KeyboardInterrupt:
        return 130
    except (
        OSError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        yaml.YAMLError,
        TimeoutExpired,
    ) as exc:
        print(f"somna: {exc}", file=sys.stderr)
        return 1
