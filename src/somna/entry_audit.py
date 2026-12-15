"""Re-read objects and re-execute the predicate before trusting any saved log."""

import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from .challenge import STEPS, fixture
from .core import digest
from .entry import NOT_APPLICABLE, Entry
from .evaluation import score
from .external import (
    UNITS,
    arms,
    design,
    engine_hash,
    hashes_design,
    observation,
    ordering,
    reference,
    session,
    state_path,
)
from .objects import Snapshot, discover, reader
from .study import csv_text, read_rows, require


def label(outcome):
    return "na" if outcome["reason"] == NOT_APPLICABLE else outcome["result"]


def attribution(name, rows, truth):
    seen = {}
    known = {}
    conflicts = set()
    last = prev = None
    paid = {}
    log = []
    counts = dict(
        adjacent=0,
        returns=0,
        hits=0,
        unchanged=0,
        false_pass=0,
        stale_fail=0,
        retained_fail=0,
        unassessable=0,
        assessable=0,
    )
    for row, ref in zip(rows, truth, strict=True):
        key = row["key"]
        i = row["ordinal"]
        actual = label(ref)
        supported = actual in ("pass", "fail")
        if key is not None:
            if supported and known.setdefault(key, actual) != actual:
                conflicts.add(key)
            if key == prev:
                counts["adjacent"] += 1
            elif key in seen:
                counts["returns"] += 1
            seen[key] = i
        prev = key
        if row["outcome"]:
            require(row["outcome"] == ref, "paid check disagrees with reference")
            last = row
            if actual == "pass":
                paid[key] = row
        elif row["action"] == "skip":
            history = row["reason"] == "historical-pass"
            source = paid.get(key) if history else last
            require(
                source and source["key"] == key and key and source["ordinal"] < i, "invalid source"
            )
            retained = label(source["outcome"])
            counts["hits" if history else "unchanged"] += 1
            counts["assessable" if supported else "unassessable"] += 1
            counts["false_pass"] += int(retained == "pass" and actual == "fail")
            counts["stale_fail"] += int(retained == "fail" and actual == "pass")
            counts["retained_fail"] += int(retained == actual == "fail")
            log.append(
                dict(
                    arm=name,
                    ordinal=i,
                    snapshot=row["snapshot"],
                    source=source["ordinal"],
                    commit=source["snapshot"],
                    age=i - source["ordinal"],
                    key=key,
                    strategy=row["strategy"],
                    checker=ref["version"],
                    target=ref["target"],
                    reason=row["reason"],
                    retained=retained,
                    actual=actual,
                    valid=(actual == retained) if supported else None,
                )
            )
    return dict(
        **counts, conflicts=len(conflicts), invalid=counts["false_pass"] + counts["stale_fail"]
    ), log


def series(values):
    return [round(fn(values) / 1e6, 5) for fn in (median, min, max)] if values else [None] * 3


def cost_table(root, plan, synthetic):
    timing = defaultdict(list)
    with (root / "timing.csv").open(encoding="utf8") as f:
        rows = list(csv.DictReader(f))
    schedule = [
        (t, i, n) for t in range(plan["rounds"]) for i, n in enumerate(ordering(plan, t, synthetic))
    ]
    for r, (t, i, n) in zip(rows, schedule, strict=True):
        require((int(r["trial"]), int(r["position"]), r["arm"]) == (t, i, n), "timing order")
        values = {k: int(v) for k, v in r.items() if k != "arm"}
        require(min(values.values()) >= 0, "negative time")
        for unit in UNITS:
            require(
                sum(v for k, v in values.items() if k.endswith(unit) and not k.startswith("total"))
                == values["total_" + unit],
                "cost mismatch",
            )
        timing[n].append(values)
    return timing


def compare(summary, timing):
    pairs = []
    for name, row in summary.items():
        if name == "always" or name.startswith("lossy"):
            continue
        key, policy = name.split("/")
        bases = ["always", key + "/stateful", "K0/" + policy]
        if policy == "historical_cache":
            bases.append(key + "/bounded_cache")
        for base in dict.fromkeys(bases):
            if base == name:
                continue
            diff = summary[base]["checks"] - row["checks"]
            gaps = [
                b["total_wall_ns"] - a["total_wall_ns"]
                for a, b in zip(timing[base], timing[name], strict=True)
            ]
            delta, low, high = series(gaps)
            threshold, minimum, maximum = series([x / diff for x in gaps] if diff else [])
            pairs.append(
                dict(
                    baseline=base,
                    alternative=name,
                    saved=diff,
                    delta_ms=delta,
                    low_ms=low,
                    high_ms=high,
                    extra_ms=threshold,
                    extra_min_ms=minimum,
                    extra_max_ms=maximum,
                    favors_alternative="above"
                    if diff > 0
                    else "below"
                    if diff < 0
                    else "constant difference",
                    paired_delta_ns=gaps,
                )
            )
    return pairs


def rebuild(repo, spec, plan, runs, synthetic, root, timing):
    events = discover(repo, spec)
    sessions = {name: session(spec, plan, *pair) for name, pair in arms(plan, synthetic).items()}
    with reader(repo) as read:
        for e, tree in events:
            entry = Entry.load(Snapshot(read, tree, plan), spec)
            for name, state in sessions.items():
                row = runs[name][e.ordinal - 1]
                key = row["strategy"]
                require(key == arms(plan, synthetic)[name][0], "strategy mismatch")
                o = observation(e, entry, key, synthetic)
                expected = state.step(e, o, entry)
                for k in ("route", "check", "memory"):
                    expected.pop(k)
                require(
                    row == dict(**expected, key=o.fingerprint, snapshot=e.snapshot, strategy=key),
                    f"invalid decision at {name}/{e.ordinal}",
                )
    for name, state in sessions.items():
        size = 0
        if name != "always":
            path = state_path(root, name)
            size = path.stat().st_size
            require(json.loads(path.read_text()) == state.checkpoint(), "checkpoint mismatch")
        require(
            all(r["state_bytes"] == size and r["bytes_written"] >= size for r in timing[name]),
            "checkpoint size mismatch",
        )


def audit(root, repo):
    plan, spec = design()
    meta = json.loads((root / "measurement.json").read_text())
    synthetic = meta["fixture"]
    require(
        meta["engine_hash"] == engine_hash() and meta["design"] == hashes_design(),
        "engine or protocol mismatch",
    )
    require(
        json.loads((root / "plan.json").read_text()) == plan
        and (root / "protocol.md").read_text(encoding="utf8")
        == Path("docs/batch_03_protocol.md").read_text(encoding="utf8"),
        "plan mismatch",
    )
    logs = read_rows(root / "decisions.jsonl")
    require([r["arm"] for r in logs] == list(arms(plan, synthetic)), "wrong arms")
    runs = {r["arm"]: r["rows"] for r in logs}
    timing = cost_table(root, plan, synthetic)
    with TemporaryDirectory() as tmp:
        if synthetic:
            repo = Path(tmp) / "fixture"
            spec = fixture(repo)
        require(repo is not None, "supply --repo with the frozen Git objects")
        require(spec == json.loads((root / "source.json").read_text()), "wrong source")
        truth, _ = reference(repo, spec, plan)
        require(truth == read_rows(root / "reference.jsonl"), "reference replay mismatch")
        if synthetic:
            require([label(r) for r in truth] == [s[2] for s in STEPS], "fixture labels differ")
        require(all(len(rows) == len(truth) for rows in runs.values()), "invalid row count")
        rebuild(repo, spec, plan, runs, synthetic, root, timing)
    require(meta["logical_hash"] == digest([spec["commits"], runs, truth]), "logical hash mismatch")
    results = {}
    reuse = []
    spans = []
    labels = [label(x) for x in truth]
    for name, rows in runs.items():
        stats, records = attribution(name, rows, truth)
        reuse.extend(records)
        metrics, episodes = score(
            "entry", name, rows, ["unknown" if x == "na" else x for x in labels], None
        )
        spans.extend(episodes)
        cost = timing[name]
        phases = {
            k.removesuffix("_ns") + "_ms": series([x[k] for x in cost])[0]
            for k in cost[0]
            if k.endswith("_ns")
        }
        _, low, high = series([x["total_wall_ns"] for x in cost])
        results[name] = dict(
            **metrics,
            **stats,
            **phases,
            low_ms=low,
            high_ms=high,
            applicable=len(rows) - labels.count("na"),
            known=labels.count("pass") + labels.count("fail"),
            na=labels.count("na"),
            unresolved=labels.count("unknown"),
            saved=len(rows) - metrics["checks"],
            state_bytes=cost[0]["state_bytes"],
            bytes_written=cost[0]["bytes_written"],
        )
    for name, row in results.items():
        key, policy = arms(plan, synthetic)[name]
        row["vs_last"] = (
            results[key + "/stateful"]["checks"] - row["checks"] if name != "always" else None
        )
        row["vs_K0"] = (
            results["K0/" + policy]["checks"] - row["checks"] if name != "always" else None
        )
        row["qualified"] = not (row["conflicts"] or row["invalid"] or row["unassessable"])
    if synthetic:
        require(not results["lossy/stateful"]["qualified"], "failed negative control")
    return (
        results,
        runs,
        labels,
        {
            "summary.csv": csv_text(list(results.values())),
            "reuse.csv": csv_text(reuse, ("arm", "ordinal", "source", "valid")),
            "episodes.csv": csv_text(
                spans, ("trace", "policy", "start", "end", "eligible", "first", "delay")
            ),
            "contrasts.csv": csv_text(compare(results, timing)),
        },
    )
