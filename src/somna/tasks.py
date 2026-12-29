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
import uuid
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path

from . import budget, reads, workspace
from .core import digest
from .discovery import Discovery
from .models import learning, review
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
            <= {
                "runner",
                "targets",
                "inputs",
                "timeout",
                "depends_on",
                "discovery",
                "trace_reads",
                "env_inputs",
                "network",
            },
            f"{name}: check runner, targets, inputs, env_inputs, network, depends_on, discovery, trace_reads and timeout",
        )
        require(spec["runner"] in RUNNERS, f"{name}: choose pytest, unittest or ruff")
        if "network" in spec:
            require(
                spec["network"] == "live"
                or (spec["network"] == "detect" and spec["runner"] != "ruff"),
                f"{name}: network must be 'live' or 'detect' (Python tests only)",
            )
        names = spec.get("env_inputs", [])
        require(
            isinstance(names, list)
            and len(names) <= 64
            and all(
                isinstance(k, str) and re.fullmatch("[A-Za-z_][A-Za-z0-9_]{0,127}", k)
                for k in names
            )
            and len({os.path.normcase(k) for k in names}) == len(names),
            f"{name}: env_inputs must list distinct environment variable names",
        )
        if names:
            spec["env_inputs"] = sorted(names)
        else:
            spec.pop("env_inputs", None)
        if "trace_reads" in spec:
            require(
                spec["runner"] != "ruff" and type(spec["trace_reads"]) is bool,
                f"{name}: trace_reads must be a boolean for Python tests",
            )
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


def environment_key(names):
    # Missing, empty and nonempty values are different inputs. Never persist raw values.
    return digest([[k, os.environ.get(k)] for k in names]) if names else None


def new_batch():
    """A live pass may satisfy dependents in this invocation only."""
    return uuid.uuid4().hex


def plan(
    repo, state_dir=None, names=(), *, reader=None, observation=None, with_deps=False, batch=None
):
    checkout = digest(workspace.checkout_identity(repo))
    inventory, checked, observed = observation if observation is not None else (None, None, {})
    specs = config(repo, observed.get(CONFIG))
    selected = list(dict.fromkeys(names or specs))
    require(all(name in specs for name in selected), "unknown responsibility")
    requested = set(selected)
    selected = ordered(specs, selected)
    paths = {name: specs[name]["inputs"] + specs[name]["targets"] for name in selected}
    states = {
        name: cache_root(state_dir) / ("task-" + digest([str(repo), name]) + ".json")
        for name in selected
    }
    history = {}
    resets = {}
    for name, path in states.items():
        entry = load(path)
        if entry and entry.get("checkout") != checkout:
            resets[name] = "checkout changed" if "checkout" in entry else "legacy evidence"
            entry = None
        history[name] = entry
    learned = {
        name: (history[name] or {}).get("runtime_inputs", [])
        if specs[name].get("trace_reads")
        else []
        for name in selected
    }
    wide_tasks = {
        name
        for name in selected
        if specs[name].get("trace_reads") and (history[name] or {}).get("trace_workspace")
    }
    discover = any(specs[name].get("discovery") == "imports" for name in selected)
    files, bodies = workspace.snapshot(
        repo,
        [] if wide_tasks else selection(sum(paths.values(), [])),
        extra={p for group in learned.values() for p in group},
        reader=reader,
        names=inventory,
        checked=checked,
        python_sources=discover,
    )
    require(
        digest(workspace.checkout_identity(repo)) == checkout, "checkout changed during planning"
    )
    graph = Discovery(files, observed | bodies) if discover else None
    plans = {}
    runtimes = {}
    for name in selected:
        spec = specs[name]
        path = states[name]
        old = history[name]
        prior = old["files"] if old else {}
        inputs = {p: v for p, v in files.items() if workspace.included(p, paths[name])}
        inferred, fallback = [], None
        if spec.get("discovery") == "imports":
            reached, fallback = graph.follow(inputs, spec["runner"] == "pytest")
            inferred = sorted(reached - inputs.keys())
            inputs.update((p, files[p]) for p in inferred)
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
        env_inputs = spec.get("env_inputs", [])
        env_key = environment_key(env_inputs)
        fingerprint = digest(["task/4", checkout, spec, command(spec), env, inputs])
        if env_inputs:
            fingerprint = digest(["env/1", fingerprint, env_key])
        if upstream:
            fingerprint = digest(["depends/1", fingerprint, upstream])
        trace = spec.get("trace_reads", False)
        base = fingerprint
        wide = name in wide_tasks
        tracked = sorted((files.keys() if wide else set(learned[name])) - inputs.keys())
        if trace:
            fingerprint = reads.fingerprint(base, tracked, files, wide)
            inputs.update((p, files[p]) for p in tracked if p in files)
            blocked.extend(p for p in tracked if p in files and files[p][0] == "unsupported")
        changed = sorted(p for p in inputs.keys() | prior.keys() if inputs.get(p) != prior.get(p))
        signal = old.get("network_signal") if old and old["fingerprint"] == fingerprint else None
        live_reason = "declared" if spec.get("network") == "live" else signal
        if not live_reason and any(plans[d]["live_reason"] for d in deps):
            live_reason = "dependency"
        if blocked:
            status = "blocked"
        elif not old:
            status = "new"
        elif fingerprint != old["fingerprint"]:
            status = "stale"
        else:
            status = old["status"]
            if status == "passed" and live_reason and (not batch or batch != old.get("batch")):
                status = "stale"
        # Cost history is independent of content validity. Never use it as pass evidence.
        cost_key = digest(
            ["cost/1", spec, command(spec), env, str(reader) if reader else None, wide, env_key]
        )
        costs = budget.history(old, cost_key)
        outcomes = budget.outcomes(old, cost_key)
        plans[name] = dict(
            checkout=checkout,
            previous_result=(old["status"], old["fingerprint"]) if old else None,
            env_key=env_key,
            env_inputs=env_inputs,
            environment_changed=old is not None and env_key != old.get("env_key"),
            reset_reason=resets.get(name),
            outcomes=outcomes,
            recent_failures=sum(outcomes),
            recent_checks=len(outcomes),
            risk_score=budget.score(outcomes, budget.estimate(costs)),
            costs=costs,
            cost_key=cost_key,
            estimate_seconds=budget.estimate(costs),
            cost_samples=len(costs),
            trace_reads=trace,
            live_reason=live_reason,
            network_signal=signal,
            detect_network=spec.get("network") == "detect",
            trace_workspace=wide,
            runtime_inputs=tracked,
            base=base,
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
    return {
        k: v
        for k, v in row.items()
        if k
        not in (
            "files",
            "state",
            "upstream",
            "checkout",
            "previous_result",
            "env_key",
            "base",
            "costs",
            "cost_key",
            "outcomes",
        )
    }


def run_one(repo, state_dir, name, force=False, row=None, *, reader=None, batch=None):
    if row is None:
        row = plan(repo, state_dir, [name], reader=reader, batch=batch)[0]
    require(
        row["checkout"] == digest(workspace.checkout_identity(repo)),
        "checkout changed after planning",
    )
    require(
        environment_key(row["env_inputs"]) == row["env_key"], "environment changed after planning"
    )
    if row["status"] == "blocked" or row["status"] == "passed" and not force:
        return dict(public(row), ran=False)
    started = time.perf_counter()
    # A cancelled or interrupted rerun must not leave the older pass in force.
    persist(
        Path(row["state"]),
        dict(
            status="incomplete",
            network_signal=row["network_signal"],
            checkout=row["checkout"],
            env_key=row["env_key"],
            cost_key=row["cost_key"],
            costs=row["costs"],
            outcomes=row["outcomes"],
            trace_workspace=row["trace_workspace"],
            runtime_inputs=row["runtime_inputs"],
            upstream=row["upstream"],
            at=datetime.now(UTC).isoformat(timespec="seconds"),
            files=row["files"],
            fingerprint=row["fingerprint"],
        ),
    )
    trace = row["trace_reads"]
    instrument = trace or row["detect_network"]
    observed = None
    if trace:
        before, _ = workspace.snapshot(repo, [], reader=reader)
    code = None
    with (
        tempfile.TemporaryFile() as log,
        tempfile.TemporaryDirectory() if instrument else nullcontext() as folder,
    ):
        cmd = row["command"]
        if instrument:
            output = Path(folder) / "opens"
            cmd = reads.instrument(cmd, output, files=trace)
        start = time.monotonic()
        try:
            proc = subprocess.run(
                cmd,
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
        elapsed = round(time.monotonic() - start, 3)
        if instrument and status in ("passed", "failed"):
            try:
                observed, child, network = reads.decode(output)
                signal = "socket" if network else row["network_signal"]
                if child and row["detect_network"] and not signal:
                    signal = "subprocess"
                if signal:
                    row = dict(
                        row,
                        network_signal=signal,
                        live_reason=signal if row["live_reason"] != "declared" else "declared",
                    )
            except (OSError, ValueError):
                if status == "passed":
                    status = "unconfirmed"
        length = log.seek(0, os.SEEK_END)
        log.seek(max(0, length - 4096))
        tail = log.read().decode("utf8", "replace")
    if (
        row["runner"] == "unittest"
        and status == "passed"
        and not re.search(r"^Ran [1-9][0-9]* tests? in ", tail, re.M)
    ):
        status = "unconfirmed"
    try:
        if trace and status == "passed":
            end, _ = workspace.snapshot(repo, [], reader=reader)
            wide = child or row["trace_workspace"]
            if wide and (before != end or any(v[0] == "unsupported" for v in end.values())):
                raise ValueError("cannot confirm subprocess inputs")
            opened = reads.match(observed, before, end)
        after = plan(repo, state_dir, [name], reader=reader, batch=batch)[0]
        if after["blocked"] or after["fingerprint"] != row["fingerprint"]:
            status = "unstable"
        elif trace and status == "passed":
            if wide:
                declared = row["files"].keys() - set(row["runtime_inputs"])
                tracked = sorted(end.keys() - declared)
                updated = end
            else:
                new = opened - row["files"].keys()
                tracked = sorted(new | set(row["runtime_inputs"]))
                updated = {**row["files"], **{p: end[p] for p in new}}
            row = dict(
                row,
                runtime_inputs=tracked,
                files=updated,
                trace_workspace=wide,
                fingerprint=reads.fingerprint(row["base"], tracked, updated, wide),
            )
    except (OSError, ValueError):
        status = "unstable"
    measured = max(round(time.perf_counter() - started, 6), 0.000001)
    samples = row["costs"]
    if status == "passed":
        samples = (samples + [measured])[-5:]
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    persist(
        Path(row["state"]),
        dict(
            status=status,
            network_signal=row["network_signal"],
            batch=batch if status == "passed" and row["live_reason"] else None,
            checkout=row["checkout"],
            env_key=row["env_key"],
            cost_key=row["cost_key"],
            costs=samples,
            outcomes=budget.update(row["outcomes"], status),
            trace_workspace=row["trace_workspace"],
            upstream=row["upstream"],
            runtime_inputs=row["runtime_inputs"],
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
        cost_seconds=measured,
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
        policy = cmd.add_mutually_exclusive_group()
        policy.add_argument(
            "--audit-budget",
            type=budget.seconds,
            metavar="SECONDS",
            help="soft time budget to recheck matching passes, excluding required work",
        )
        cmd.add_argument(
            "--audit-policy",
            choices=("oldest", "risk"),
            help="rank optional rechecks by oldest pass (default) or recent failures per second",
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
                "--collect", action="store_true", help="save required check outcomes locally"
            )
            cmd.add_argument(
                "--all", action="store_true", help="select all declared responsibilities"
            )
            policy.add_argument(
                "--force", action="store_true", help="also run matching prior passes"
            )


def preview(rows, limit, policy="oldest"):
    chosen = budget.choose(rows, limit or 0, policy)
    for row in rows:
        item = public(row)
        if limit is not None:
            item["audit_policy"] = policy
            item["decision"] = budget.decision(row, chosen, limit)
        yield item


def run_rows(
    repo,
    state_dir,
    rows,
    force,
    reader,
    *,
    announce=False,
    collect=False,
    audit_budget=None,
    audit_policy="oldest",
):
    batch = new_batch()
    refresh = False
    remaining = audit_budget or 0
    chosen = budget.choose(rows, remaining, audit_policy)
    for row in rows:
        if announce:
            print("Checking", row["name"], flush=True)
        if refresh:
            row = plan(repo, state_dir, [row["name"]], reader=reader, batch=batch)[0]
        action = budget.decision(row, chosen, remaining)
        item = run_one(
            repo,
            state_dir,
            row["name"],
            force or action == "audit",
            row,
            reader=reader,
            batch=batch,
        )
        if collect and not force and action != "audit":
            learning.record(state_dir, row, item)
        if audit_budget is not None:
            if action == "audit":
                remaining = max(0, remaining - item["cost_seconds"])
            item.update(
                decision=action,
                audit_policy=audit_policy,
                audit_remaining_seconds=round(remaining, 6),
            )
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
        run_rows(
            repo,
            args.state_dir,
            rows,
            args.force,
            args.reader,
            announce=not args.json,
            collect=args.collect,
            audit_budget=args.audit_budget,
            audit_policy=args.audit_policy or "oldest",
        )
        if running
        else preview(rows, args.audit_budget, args.audit_policy or "oldest")
    )
    for item in items:
        report.append(item)
        if not args.json:
            suffix = f" in {item['seconds']}s" if item.get("ran") else ""
            if running and not item["ran"] and item["status"] == "passed":
                suffix = " (reused, no execution)"
            print(f"{item['name']}  {item['status']}{suffix}  {item['runner']}")
            if item.get("review"):
                print("  Review", review.describe(item["review"]))
            if item["live_reason"]:
                print("  Live network check. Pass applies to this batch only.", item["live_reason"])
            if item["environment_changed"]:
                print("  Declared environment changed")
            if item["reset_reason"]:
                print("  Previous evidence ignored", item["reset_reason"])
            if "decision" in item:
                estimate = item["estimate_seconds"]
                price = f"{estimate:.3f}s" if estimate is not None else "unknown"
                print(f"  {item['decision']}  estimate {price} ({item['cost_samples']} samples)")
                if item["audit_policy"] == "risk":
                    score = item["risk_score"]
                    label = "unpriced" if score is None else f"{score:.4g}"
                    print(
                        f"  Risk priority {label} from {item['recent_failures']} failures in {item['recent_checks']} checks"
                    )
                if running and item["decision"] == "audit":
                    print(f"  Recheck cost {item['cost_seconds']:.3f}s")
            if not running:
                print("  " + subprocess.list2cmdline(item["command"]))
            if item["trace_workspace"]:
                print("  Subprocess observed. Tracking the visible working tree.")
            if item["trace_reads"]:
                print(
                    "  Runtime inputs",
                    ascii(item["runtime_inputs"][:8]),
                    f"({len(item['runtime_inputs'])} total)",
                )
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
                item["changed"]
                or not (
                    item["changed_dependencies"]
                    or item["environment_changed"]
                    or item["live_reason"]
                )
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
