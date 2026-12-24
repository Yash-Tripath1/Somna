"""Plan named local checks. Only explicit run and shadow commands may execute project checks."""

import importlib.metadata
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path

from . import workspace
from .core import digest
from .discovery import Discovery
from .monitor import cache_root, load, persist, require, selection

CONFIG = "somna.toml"
RUNNERS = ("pytest", "unittest", "ruff")


def config(repo, raw=None):
    if raw is None:
        info = workspace.inspect_path(repo, CONFIG)
        require(info and info.st_size <= 65536, "need a regular somna.toml up to 64 KiB")
        raw = workspace.read_file(repo, CONFIG, info, 65536)
    require(len(raw) <= 65536, "somna.toml exceeds 64 KiB")
    try:
        data = tomllib.loads(raw.decode("utf8"))
    except RecursionError as exc:
        raise ValueError("invalid somna.toml") from exc
    require(set(data) == {"responsibilities"}, "expected [responsibilities.NAME] in somna.toml")
    tasks = data["responsibilities"]
    require(isinstance(tasks, dict) and 1 <= len(tasks) <= 64, "declare 1 to 64 responsibilities")
    for name, spec in tasks.items():
        require(re.fullmatch("[a-z][a-z0-9_-]{0,47}", name), "invalid responsibility name")
        require(
            isinstance(spec, dict)
            and {"runner", "targets"}
            <= set(spec)
            <= {"runner", "targets", "inputs", "timeout", "depends_on", "discovery"},
            f"{name}: check runner, targets, inputs, depends_on, discovery and timeout",
        )
        require(spec["runner"] in RUNNERS, f"{name}: choose pytest, unittest or ruff")
        if spec["runner"] != "ruff":
            spec.setdefault("discovery", "imports")
        require(
            spec.get("discovery", "manual") in ("manual", "imports")
            and (spec["runner"] != "ruff" or "discovery" not in spec),
            f"{name}: discovery must be imports or manual for Python tests only",
        )
        spec.setdefault("timeout", 300)
        require(
            type(spec["timeout"]) is int and 1 <= spec["timeout"] <= 3600,
            f"{name}: timeout must be 1 to 3600 seconds",
        )
        for key in ("targets", "inputs"):
            paths = spec.setdefault(key, [])
            require(
                isinstance(paths, list)
                and len(paths) <= 128
                and all(
                    isinstance(p, str)
                    and re.fullmatch(r"[A-Za-z0-9_.][A-Za-z0-9_. /+-]{0,240}", p)
                    and all(part.casefold() != ".git" for part in p.split("/"))
                    for p in paths
                ),
                f"{name}: use literal repository paths",
            )
            spec[key] = selection(paths)
        require(
            spec["targets"] and (spec["runner"] != "unittest" or len(spec["targets"]) == 1),
            f"{name}: supply targets, one directory for unittest",
        )
        deps = spec.get("depends_on", [])
        require(
            isinstance(deps, list)
            and all(isinstance(dep, str) and dep in tasks for dep in deps)
            and len(set(deps)) == len(deps),
            f"{name}: depends_on must name distinct existing responsibilities",
        )
        if deps:
            spec["depends_on"] = sorted(deps)
        else:
            spec.pop("depends_on", None)
    ordered(tasks, tasks)
    return tasks


def ordered(specs, names):
    """Stable postorder traversal. Shared prerequisites are planned once."""
    result = {}
    stack = []

    def visit(name):
        if name in stack:
            raise ValueError("responsibility cycle: " + " -> ".join([*stack, name]))
        if name in result:
            return
        stack.append(name)
        for dep in specs[name].get("depends_on", []):
            visit(dep)
        stack.pop()
        result[name] = None

    for name in names:
        visit(name)
    return list(result)


def command(spec):
    runner = spec["runner"]
    opts = {"pytest": ["-q", "--"], "unittest": ["discover", "-s"], "ruff": ["check", "--"]}[runner]
    return [sys.executable, "-B", "-m", runner, *opts, *spec["targets"]]


def runtime(runner):
    version = platform.python_version()
    if runner != "unittest":
        try:
            version = importlib.metadata.version(runner)
        except importlib.metadata.PackageNotFoundError:
            version = None
    return [sys.executable, platform.python_version(), platform.system(), version]


def plan(repo, state_dir=None, names=(), *, reader=None, observation=None, with_deps=False):
    inventory, checked, observed = observation if observation is not None else (None, None, {})
    specs = config(repo, observed.get(CONFIG))
    selected = list(dict.fromkeys(names or specs))
    require(all(name in specs for name in selected), "unknown responsibility")
    requested = set(selected)
    selected = ordered(specs, selected)
    paths = {name: specs[name]["inputs"] + specs[name]["targets"] for name in selected}
    discover = any(specs[name].get("discovery") == "imports" for name in selected)
    files, bodies = workspace.snapshot(
        repo,
        selection(sum(paths.values(), [])),
        reader=reader,
        names=inventory,
        checked=checked,
        python_sources=discover,
    )
    graph = Discovery(files, observed | bodies) if discover else None
    plans = {}
    runtimes = {}
    for name in selected:
        spec = specs[name]
        path = cache_root(state_dir) / ("task-" + digest([str(repo), name]) + ".json")
        old = load(path)
        prior = old["files"] if old else {}
        inputs = {p: v for p, v in files.items() if workspace.included(p, paths[name])}
        inferred, fallback = [], None
        if spec.get("discovery") == "imports":
            reached, fallback = graph.follow(inputs, spec["runner"] == "pytest")
            inferred = sorted(reached - inputs.keys())
            inputs.update((p, files[p]) for p in inferred)
        changed = sorted(p for p in inputs.keys() | prior.keys() if inputs.get(p) != prior.get(p))
        blocked = [s for s in paths[name] if not any(workspace.included(p, [s]) for p in inputs)]
        blocked.extend(p for p, v in inputs.items() if v[0] == "unsupported")
        if spec["runner"] not in runtimes:
            runtimes[spec["runner"]] = runtime(spec["runner"])
        env = runtimes[spec["runner"]]
        if env[-1] is None:
            blocked.append("missing " + spec["runner"] + " in active Python environment")
        deps = spec.get("depends_on", [])
        upstream = {d: plans[d]["fingerprint"] for d in deps}
        waiting = {d: plans[d]["status"] for d in deps if plans[d]["status"] != "passed"}
        for d, state in waiting.items():
            blocked.append(f"{d} ({state})")
        before = old.get("upstream", {}) if old else {}
        indirect = (
            sorted(d for d in before.keys() | upstream.keys() if before.get(d) != upstream.get(d))
            if old
            else []
        )
        fingerprint = digest(["task/3", spec, command(spec), env, inputs])
        if upstream:
            fingerprint = digest(["depends/1", fingerprint, upstream])
        if blocked:
            status = "blocked"
        elif not old:
            status = "new"
        elif fingerprint != old["fingerprint"]:
            status = "stale"
        else:
            status = old["status"]
        plans[name] = dict(
            discovered=inferred,
            fallback=fallback,
            depends_on=deps,
            upstream=upstream,
            changed_dependencies=indirect,
            waiting_for=waiting,
            name=name,
            reader="native" if reader else "python",
            status=status,
            runner=spec["runner"],
            command=command(spec),
            files=inputs,
            changed=changed,
            blocked=blocked,
            fingerprint=fingerprint,
            state=str(path),
            timeout=spec["timeout"],
            last=old["at"] if old else None,
        )
    return [row for name, row in plans.items() if with_deps or name in requested]


def public(row):
    return {k: v for k, v in row.items() if k not in ("files", "state", "upstream")}


def run_one(repo, state_dir, name, force=False, row=None, *, reader=None):
    if row is None:
        row = plan(repo, state_dir, [name], reader=reader)[0]
    if row["status"] == "blocked" or row["status"] == "passed" and not force:
        return dict(public(row), ran=False)
    # A cancelled or interrupted rerun must not leave the older pass in force.
    persist(
        Path(row["state"]),
        dict(
            status="incomplete",
            upstream=row["upstream"],
            at=datetime.now(UTC).isoformat(timespec="seconds"),
            files=row["files"],
            fingerprint=row["fingerprint"],
        ),
    )
    start = time.monotonic()
    code = None
    with tempfile.TemporaryFile() as log:
        try:
            proc = subprocess.run(
                row["command"],
                cwd=repo,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=row["timeout"],
                check=False,
            )
            code = proc.returncode
            status = "passed" if code == 0 else "failed"
        except subprocess.TimeoutExpired:
            status = "timeout"
        length = log.seek(0, os.SEEK_END)
        log.seek(max(0, length - 4096))
        tail = log.read().decode("utf8", "replace")
    if (
        row["runner"] == "unittest"
        and status == "passed"
        and not re.search(r"^Ran [1-9][0-9]* tests? in ", tail, re.M)
    ):
        status = "unconfirmed"
    elapsed = round(time.monotonic() - start, 3)
    try:
        after = plan(repo, state_dir, [name], reader=reader)[0]
        if after["blocked"] or after["fingerprint"] != row["fingerprint"]:
            status = "unstable"
    except (OSError, ValueError):
        status = "unstable"
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    persist(
        Path(row["state"]),
        dict(
            status=status,
            upstream=row["upstream"],
            at=stamp,
            files=row["files"],
            fingerprint=row["fingerprint"],
            seconds=elapsed,
            exit_code=code,
        ),
    )
    return dict(
        public(row),
        ran=True,
        status=status,
        seconds=elapsed,
        exit_code=code,
        last=stamp,
        output=tail,
    )


def add_commands(commands):
    for action, help_text in (
        ("plan", "show which local responsibilities need work"),
        ("shadow", "run all tasks selectively then force a second pass in a trusted checkout"),
        ("run", "execute selected tests or lint in a trusted working tree"),
    ):
        cmd = commands.add_parser(action, help=help_text, description=help_text)
        cmd.add_argument("--repo", type=Path, default=Path("."))
        cmd.add_argument("--state-dir", type=Path)
        cmd.add_argument("--json", action="store_true")
        cmd.add_argument(
            "--reader", type=Path, help="absolute path to the trusted Somna reader binary"
        )
        if action == "shadow":
            continue
        cmd.add_argument(
            "--with-deps",
            action="store_true",
            help="include prerequisite responsibilities in dependency order",
        )
        cmd.add_argument("names", nargs="*")
        if action == "run":
            cmd.add_argument(
                "--all", action="store_true", help="select all declared responsibilities"
            )
            cmd.add_argument("--force", action="store_true", help="also run matching prior passes")


def run_rows(repo, state_dir, rows, force, reader, *, announce=False):
    refresh = False
    for row in rows:
        if announce:
            print("Checking", row["name"], flush=True)
        item = run_one(repo, state_dir, row["name"], force, None if refresh else row, reader=reader)
        refresh = refresh or item["ran"]
        yield item


def execute(args):
    repo = workspace.root(args.repo)
    running = args.command == "run"
    if running:
        require(bool(args.names) != args.all, "use run NAME ... or run --all in a trusted project")
    rows = plan(repo, args.state_dir, args.names, reader=args.reader, with_deps=args.with_deps)
    report = []
    items = (
        run_rows(repo, args.state_dir, rows, args.force, args.reader, announce=not args.json)
        if running
        else map(public, rows)
    )
    for item in items:
        report.append(item)
        if not args.json:
            suffix = f" in {item['seconds']}s" if item.get("ran") else ""
            if running and not item["ran"] and item["status"] == "passed":
                suffix = " (reused, no execution)"
            print(f"{item['name']}  {item['status']}{suffix}  {item['runner']}")
            if not running:
                print("  " + subprocess.list2cmdline(item["command"]))
            if item["fallback"]:
                print("  Tracking all Python files", ascii(item["fallback"]))
            elif item["discovered"]:
                print(
                    "  Discovered",
                    ascii(item["discovered"][:8]),
                    f"({len(item['discovered'])} total)",
                )
            if item["changed_dependencies"]:
                print("  Changed prerequisites", ", ".join(item["changed_dependencies"]))
            if item["waiting_for"] and running and not (args.with_deps or args.all):
                print("  Include prerequisites with --with-deps")
            if item["blocked"]:
                print("  Blocked by", ascii(item["blocked"]))
            elif item["status"] == "stale" and (
                item["changed"] or not item["changed_dependencies"]
            ):
                print(
                    "  Changed",
                    ascii(item["changed"][:8]) if item["changed"] else "configuration or runtime",
                )
            if item.get("output"):
                print(item["output"].replace("\x1b", "?").rstrip())
    if args.json:
        print(json.dumps(report, sort_keys=True))
    return 0 if all(item["status"] == "passed" for item in report) else 2
