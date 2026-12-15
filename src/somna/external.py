"""Operational, end-to-end Batch 03 replay. No reference data enter a policy."""

import json
import platform
import random
import sys
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from .challenge import fixture
from .config import DEFAULT
from .core import Observation, digest, save
from .engine import Session, clock, elapsed
from .entry import CHECKER, KEYS, Entry
from .objects import Snapshot, discover, reader
from .sources import git
from .study import csv_text, require, write_rows

FOLDER = Path("experiments/batch_03")
UNITS = ("wall_ns", "cpu_ns")


def design():
    plan = json.loads((FOLDER / "pilot.json").read_text())
    spec = json.loads((FOLDER / "source.json").read_text())
    require(
        plan["keys"] == list(KEYS)
        and plan["budget"] is None
        and spec["checker"] == CHECKER
        and len(spec["commits"]) == plan["window"],
        "unexpected study design",
    )
    return plan, spec


def hashes_design():
    files = [
        FOLDER / "pilot.json",
        FOLDER / "source.json",
        FOLDER / "selection.md",
        Path("docs/batch_03_protocol.md"),
    ]
    return {p.name: digest(p.read_text(encoding="utf8")) for p in files}


def arms(plan, synthetic=False):
    items = {"always": ("none", "always")}
    for key in plan["keys"]:
        for name in plan["policies"]:
            items[f"{key}/{name}"] = (key, name)
    if synthetic:
        items["lossy/stateful"] = ("lossy", "stateful")
    return items


def ordering(plan, trial, synthetic):
    names = list(arms(plan, synthetic))
    random.Random(plan["order_seed"] + trial).shuffle(names)
    return names


def session(spec, plan, key, policy):
    cfg = {
        **DEFAULT,
        "cache_capacity": plan["capacity"],
        "budget": {"unit": "check", "limit": plan["budget"]},
        "key": key,
        "layout": spec["layout"],
        "parser": platform.python_version(),
    }
    return Session(policy, cfg, 0, "entry", target=spec["target"], version=CHECKER)


def observation(e, item, key, synthetic):
    if key == "lossy" and synthetic:
        value = digest(item.binding) if item.binding and not item.problem else None
    else:
        value = None if key == "none" else item.key(key)
    return Observation(e.ordinal, (), True, value is not None, value, (), key)


def operational(repo, spec, plan, key, policy, synthetic, path):
    start = clock()
    events = discover(repo, spec)
    state = session(spec, plan, key, policy)
    phases = {"discovery": elapsed(start)}
    written = retries = 0
    rows = []
    with reader(repo) as read:
        for e, tree in events:
            then = clock()
            item = Entry.load(Snapshot(read, tree, plan), spec)
            profile = {"inputs": elapsed(then)}
            then = clock()
            o = observation(e, item, key, synthetic)
            profile["key"] = elapsed(then)
            r = state.step(e, o, item, path, profile=profile)
            written += profile.pop("bytes")
            retries += profile.pop("retries")
            for phase in ("route", "check"):
                profile[phase] = r.pop(phase)
            r.pop("memory")
            for phase, pair in profile.items():
                dest = phases.setdefault(phase, dict.fromkeys(UNITS, 0))
                for unit in UNITS:
                    dest[unit] += pair[unit]
            rows.append(dict(**r, snapshot=e.snapshot, key=o.fingerprint, strategy=key))
    total = elapsed(start)
    phases["other"] = {u: total[u] - sum(p[u] for p in phases.values()) for u in UNITS}
    phases["total"] = total
    return rows, dict(
        bytes_written=written,
        retries=retries,
        state_bytes=path.stat().st_size if path.exists() else 0,
        **{f"{p}_{u}": v for p, t in phases.items() for u, v in t.items()},
    )


def reference(repo, spec, plan):
    start = clock()
    rows = []
    events = discover(repo, spec)
    with reader(repo) as read:
        for e, tree in events:
            item = Entry.load(Snapshot(read, tree, plan), spec)
            rows.append(asdict(item.check(e.snapshot, spec["target"])))
    return rows, elapsed(start)


def engine_hash():
    names = (
        "entry",
        "external",
        "objects",
        "challenge",
        "engine",
        "core",
        "policies",
        "config",
        "contract",
        "sources",
    )
    return digest(
        {n: Path(__file__).with_name(n + ".py").read_text(encoding="utf8") for n in names}
    )


def state_path(root, arm):
    return root / "state" / (arm.replace("/", "-") + ".json")


def measure(repo, root):
    plan, spec = design()
    synthetic = repo is None
    root.mkdir(parents=True, exist_ok=False)
    (root / "state").mkdir()
    with TemporaryDirectory() as tmp:
        generation = None
        if synthetic:
            start = clock()
            repo = Path(tmp) / "fixture"
            spec = fixture(repo)
            generation = elapsed(start)
        runs = {}
        timing = []
        for trial in range(plan["rounds"]):
            for position, name in enumerate(ordering(plan, trial, synthetic)):
                key, policy = arms(plan, synthetic)[name]
                rows, cost = operational(
                    repo, spec, plan, key, policy, synthetic, state_path(root, name)
                )
                if trial == 0:
                    runs[name] = rows
                else:
                    require(rows == runs[name], "actions changed across timing rounds")
                timing.append(dict(trial=trial, position=position, arm=name, **cost))
            print("Completed timing round", trial + 1, flush=True)
        write_rows(
            root / "decisions.jsonl", [dict(arm=a, rows=runs[a]) for a in arms(plan, synthetic)]
        )
        truth, ref_cost = reference(repo, spec, plan)
        write_rows(root / "reference.jsonl", truth)
        (root / "timing.csv").write_bytes(csv_text(timing).encode())
        save(root / "source.json", spec)
        save(root / "plan.json", plan)
        (root / "protocol.md").write_bytes(Path("docs/batch_03_protocol.md").read_bytes())
        meta = dict(
            schema=3,
            fixture=synthetic,
            engine_hash=engine_hash(),
            design=hashes_design(),
            logical_hash=digest([spec["commits"], runs, truth]),
            python=sys.version.split()[0],
            platform=platform.platform(),
            git=git(repo, "--version").decode().strip(),
            reference=ref_cost,
            generation=generation,
        )
        save(root / "measurement.json", meta)
        return meta
