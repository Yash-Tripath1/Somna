"""Propose local checks from Git-visible files without importing the project."""

import json
import tomllib
from pathlib import Path, PurePosixPath

from . import tasks, workspace
from .monitor import require

MANIFESTS = {
    "pyproject.toml",
    "setup.cfg",
    "setup.py",
    "tox.ini",
    "pytest.ini",
    ".pytest.ini",
    "pytest.toml",
    ".pytest.toml",
    "conftest.py",
    "uv.lock",
    "poetry.lock",
    "pdm.lock",
    "Pipfile",
    "Pipfile.lock",
    "requirements.txt",
    "requirements-dev.txt",
}
RUFF = {"ruff.toml", ".ruff.toml"}
GUIDANCE = (
    'Review paths, data files and env_inputs. Set network = "live" for known service checks.',
    "Run somna plan to review commands. Only use somna agent --apply in a trusted checkout.",
)


def add_command(commands):
    cmd = commands.add_parser("init", help="create a starter somna.toml without running checks")
    cmd.add_argument("--repo", type=Path, default=Path("."), help="directory in a Git checkout")
    cmd.add_argument("--dry-run", action="store_true", help="preview even if somna.toml exists")
    cmd.add_argument("--json", action="store_true", help="machine-readable result")
    cmd.add_argument("--tests", help="use this literal test directory relative to the Git root")
    cmd.add_argument(
        "--runner",
        choices=["pytest", "unittest"],
        default="pytest",
        help="test runner (default pytest, also collects unittest cases)",
    )
    cmd.add_argument("--ruff", action="store_true", help="include Ruff even without a Ruff config")


def tool_settings(root, names):
    if "pyproject.toml" not in names:
        return {}
    info = workspace.inspect_path(root, "pyproject.toml")
    require(info and info.st_size <= workspace.LIMIT, "expected regular pyproject.toml up to 1 MiB")
    data = workspace.read_file(root, "pyproject.toml", info, workspace.LIMIT)
    try:
        tool = tomllib.loads(data.decode("utf8")).get("tool", {})
    except RecursionError as exc:
        raise ValueError("invalid pyproject.toml") from exc
    require(isinstance(tool, dict), "expected [tool] in pyproject.toml")
    return tool


def test_targets(paths, tool, args):
    if args.tests is not None:
        return [args.tests.rstrip("/")]
    if args.runner == "pytest":
        pytest = tool.get("pytest", {})
        require(isinstance(pytest, dict), "expected [tool.pytest] in pyproject.toml")
        settings = pytest.get("ini_options", pytest)
        require(isinstance(settings, dict), "expected pytest settings table")
        configured = settings.get("testpaths")
        if configured:
            if isinstance(configured, str):
                configured = configured.split()
            require(
                isinstance(configured, list) and all(isinstance(p, str) for p in configured),
                "invalid testpaths, specify --tests DIR",
            )
            return [p.rstrip("/") for p in configured]
    targets = set()
    for path in paths:
        name = PurePosixPath(path).name
        matches = (
            name.startswith("test")
            if args.runner == "unittest"
            else name.startswith("test_") or name.endswith("_test.py")
        )
        if not matches:
            continue
        parts = path.split("/")
        if len(parts) == 1 and args.runner == "pytest":
            targets.add(path)
        for i, part in enumerate(parts[:-1]):
            if part in ("test", "tests"):
                targets.add("/".join(parts[: i + 1]))
                break
    return sorted(targets)


def propose(root, inventory, args):
    names = {p.decode("utf8", "surrogateescape") for p in inventory.split(b"\0") if p}
    tool = tool_settings(root, names)
    paths = sorted(p for p in names if p.endswith(".py") and workspace.inspect_path(root, p))
    targets = test_targets(paths, tool, args)
    if args.runner == "unittest":
        require(targets, "no unittest directory found with test*.py files, specify --tests DIR")
    for target in targets:
        is_file = target in paths and args.runner == "pytest" and args.tests is None
        require(
            is_file or any(p.startswith(target + "/") for p in paths),
            f"no visible Python files for {ascii(target)}, specify --tests DIR",
        )
    roots = {p.split("/", 1)[0] for p in paths}
    metadata = {p for p in MANIFESTS | RUFF if p in names and workspace.inspect_path(root, p)}
    specs = {}
    if targets:
        require(
            args.runner != "unittest" or len(targets) == 1,
            "unittest needs a single test directory, specify --tests DIR",
        )
        specs["tests"] = dict(
            runner=args.runner,
            targets=sorted(set(targets)),
            inputs=sorted((roots | (metadata - RUFF)) - set(targets)),
            trace_reads=True,
            network="detect",
        )
    if roots and (args.ruff or "ruff" in tool or metadata & RUFF):
        specs["lint"] = dict(
            runner="ruff",
            targets=sorted(roots),
            inputs=sorted(metadata & (RUFF | {"pyproject.toml", "uv.lock"})),
        )
    require(specs, "no supported checks found. Try --tests DIR, --ruff or somna check --worktree")
    lines = ["# Review inputs before running checks. Declare known API dependencies as live."]
    for name, spec in specs.items():
        lines.extend(["", f"[responsibilities.{name}]"])
        lines.extend(f"{k} = {json.dumps(v)}" for k, v in spec.items())
    text = "\n".join(lines) + "\n"
    tasks.config(root, text.encode("utf8"))
    return text, specs


def execute(args):
    root = workspace.root(args.repo)
    checkout = workspace.checkout_identity(root)
    destination = root / tasks.CONFIG
    existing = workspace.inspect_path(root, tasks.CONFIG)
    require(existing is not False, "refusing non-regular somna.toml")
    report = dict(path=str(destination), guidance=list(GUIDANCE))
    if existing and not args.dry_run:
        specs = tasks.config(root)
        report.update(status="unchanged", checks=list(specs))
    else:
        inventory = workspace.visible(root)
        if not args.dry_run:
            require(
                b"somna.toml" not in inventory.split(b"\0"),
                "somna.toml is tracked but missing. Review the deletion before initializing",
            )
        text, specs = propose(root, inventory, args)
        if args.dry_run:
            report["guidance"][-1] = (
                "Preview only. Keep your existing somna.toml or merge changes manually."
                if existing
                else "Preview only. Remove --dry-run to create somna.toml, then run somna plan."
            )
        if "tests" not in specs:
            report["guidance"].insert(
                0, "Lint only. No supported tests detected. Review custom test discovery."
            )
        if not args.dry_run:
            require(workspace.checkout_identity(root) == checkout, "checkout changed, retry")
            with destination.open("xb") as stream:
                stream.write(text.encode("utf8"))
        report.update(
            status="preview" if args.dry_run else "created", checks=list(specs), config=text
        )
    missing = sorted(
        {s["runner"] for s in specs.values() if tasks.runtime(s["runner"])[-1] is None}
    )
    if missing:
        report["guidance"].insert(0, "Missing in this Python environment: " + ", ".join(missing))
    if args.json:
        print(json.dumps(report, sort_keys=True))
    else:
        print(report["status"].capitalize(), ascii(destination.as_posix()), f"({', '.join(specs)})")
        if args.dry_run:
            print(text)
        print(*report["guidance"], sep="\n")
    return 0
