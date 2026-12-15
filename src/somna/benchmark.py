"""Interleaved, policy-specific microbenchmark over frozen Git inputs."""

import json
import platform
import random
import sys
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

from .config import DEFAULT
from .contract import ContractChecker, observe
from .core import Event, Observation, digest, save
from .engine import Session, clock, elapsed
from .policies import PERSISTENT
from .study import csv_text, file_hash, read_rows, require, write_rows
from .traces import variants

UNITS = ("wall_ns", "cpu_ns")
PHASES = ("observe", "route", "check", "update", "write")
CORE = ("benchmark", "config", "contract", "core", "engine", "policies", "sources", "traces")


def engine_hash():
    return digest(
        {name: Path(__file__).with_name(name + ".py").read_text(encoding="utf8") for name in CORE}
    )


def load_plan(path):
    plan = json.loads(path.read_text(encoding="utf8"))
    require(
        plan["schema"] == 2 and plan["budget"] is None and plan["repeats"] >= 1, "unsupported plan"
    )
    require(
        set(plan["policies"])
        == {
            "always",
            "never",
            "dependency",
            "stateful",
            "historical_cache",
            "case_last_only",
            "investigation",
        },
        "unexpected policies",
    )
    require(
        all(type(n) is int and n >= 0 for n in plan["capacities"]) and 0 in plan["capacities"],
        "invalid capacities",
    )
    require(all(0 <= p <= 1 for p in plan["variants"].values()), "bad recurrence probability")
    return plan


def policies(plan):
    return {
        **{name: (name, 4) for name in plan["policies"]},
        **{f"lru_{cap}": ("bounded_cache", cap) for cap in plan["capacities"]},
    }


def ordered(plan, trace, trial):
    names = list(policies(plan))
    random.Random(f"{plan['order_seed']}:{trace}:{trial}").shuffle(names)
    return names


def unpack(batch):
    events = []
    files = {}
    for frame in batch["frames"]:
        obj = frame["event"]
        e = Event(**{**obj, "paths": tuple(obj["paths"]), "changes": tuple(obj["changes"])})
        require(
            e.ordinal == len(events) + 1
            and e.parent == (events[-1].snapshot if events else None)
            and e.trace == batch["scope"]["trace"]
            and e.snapshot not in files,
            "invalid ancestry",
        )
        files[e.snapshot] = frame["files"]
        events.append(e)
    require(events[-1].snapshot == batch["scope"]["head"], "wrong head")
    return events, files


def run_policy(plan, batch, events, files, label, checkpoint=None):
    name, cap = policies(plan)[label]
    session = Session(name, {**DEFAULT, "cache_capacity": cap}, batch["seed"], events[0].trace)
    checker = ContractChecker(files)
    totals = {f"{phase}_{unit}": 0 for phase in PHASES for unit in UNITS}
    rows = []
    prev = None
    written = peak = 0
    for e in events:
        start = clock()
        if name in PERSISTENT or name == "dependency":
            o = observe(e, files[e.snapshot], prev)
        else:
            o = Observation(e.ordinal, e.paths, False, False, None, (), "metadata")
        profile = {"observe": elapsed(start)}
        prev = o
        row = session.step(e, o, checker, checkpoint, profile=profile)
        for phase in ("route", "check"):
            profile[phase] = row.pop(phase)
        row.pop("memory")
        for phase in PHASES:
            for unit in UNITS:
                totals[f"{phase}_{unit}"] += profile[phase][unit]
        written += profile["bytes"]
        rows.append(row)
        if name == "bounded_cache" or name == "historical_cache":
            peak = max(peak, len(session.keys))
        elif name in ("investigation", "case_last_only"):
            peak = max(
                peak,
                len(
                    {
                        r["fingerprint"]
                        for c in session.cases
                        for r in c["history"]
                        if r["result"] == "pass"
                    }
                ),
            )
    for unit in UNITS:
        totals["overhead_" + unit] = sum(
            totals[f"{phase}_{unit}"] for phase in PHASES if phase != "check"
        )
        totals["total_" + unit] = totals["overhead_" + unit] + totals["check_" + unit]
    size = checkpoint.stat().st_size if checkpoint and name in PERSISTENT else 0
    return (
        rows,
        dict(**totals, bytes_written=written, state_bytes=size, peak_keys=peak),
        session.checkpoint(),
    )


def reference(events, files):
    checker = ContractChecker(files)
    start = clock()
    outcomes = [checker.check(e.snapshot) for e in events]
    timing = elapsed(start)
    return [asdict(x) for x in outcomes], timing


def measure(plan_path, protocol, inputs, root):
    plan = load_plan(plan_path)
    batches = read_rows(inputs)
    specs = list(variants(plan))
    require(len(specs) == len(batches), "wrong trace count")
    root.mkdir(parents=True, exist_ok=False)
    (root / "state").mkdir()
    for name, path in [
        ("plan.json", plan_path),
        ("protocol.md", protocol),
        ("inputs.jsonl", inputs),
    ]:
        (root / name).write_bytes(path.read_bytes())
    timings = []
    logs = []
    meta = []
    for batch, (seed, variant, _, count) in zip(batches, specs, strict=True):
        trace = f"{variant}-{seed}"
        events, files = unpack(batch)
        require(
            batch["seed"] == seed
            and batch["variant"] == variant
            and events[0].trace == trace
            and len(events) == count,
            "wrong trace",
        )
        decisions = {}
        for trial in range(plan["repeats"]):
            for position, label in enumerate(ordered(plan, trace, trial)):
                path = root / "state" / f"{trace}-{label}.json"
                rows, stats, _ = run_policy(plan, batch, events, files, label, path)
                if trial:
                    require(rows == decisions[label], f"nonrepeatable decisions in {trace}/{label}")
                else:
                    decisions[label] = rows
                timings.append(
                    dict(trace=trace, policy=label, trial=trial, position=position, **stats)
                )
        # All policies finish on this trace before exhaustive checks.
        outcomes, timing = reference(events, files)
        logs.append(dict(trace=trace, decisions=decisions, reference=outcomes))
        meta.append(
            dict(
                trace=trace,
                **batch["offline"],
                reference_wall_ns=timing["wall_ns"],
                reference_cpu_ns=timing["cpu_ns"],
            )
        )
        print("Measured", trace, flush=True)
    write_rows(root / "records.jsonl", logs)
    for key, data in (("timing", timings), ("offline", meta)):
        (root / f"{key}.csv").write_bytes(csv_text(data).encode())
    save(
        root / "measurement.json",
        dict(
            engine_hash=engine_hash(),
            protocol_hash=file_hash(protocol),
            config_hash=file_hash(plan_path),
            python=sys.version.split()[0],
            system=platform.platform(),
            dependencies={k: version(k) for k in ("somna", "matplotlib", "numpy", "pyyaml")},
            logical_hash=logical_hash(batches, logs),
        ),
    )


def logical_hash(batches, logs):
    return digest([[b["frames"] for b in batches], logs])
