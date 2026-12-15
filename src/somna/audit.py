"""Independent reconciliation of recorded actions, paired inputs and cost summaries."""

import csv
import json
from collections import defaultdict
from statistics import median

from .benchmark import (
    engine_hash,
    load_plan,
    logical_hash,
    ordered,
    policies,
    reference,
    run_policy,
    unpack,
)
from .contract import observe
from .evaluation import ratio, score
from .policies import PERSISTENT
from .study import csv_text, file_hash, read_rows, require
from .traces import variants


def disagreement(left, right):
    fields = ("estimate", "action", "outcome")
    differences = {k: [] for k in fields}
    for i, (a, b) in enumerate(zip(left, right, strict=True), 1):
        for k in fields:
            if a[k] != b[k]:
                differences[k].append(i)
    return dict(
        request_diff=len(differences["estimate"]),
        action_diff=len(differences["action"]),
        observed_diff=len(differences["outcome"]),
        first=min((i for group in differences.values() for i in group), default=None),
    )


def recurrence(keys, labels, rows):
    seen = set()
    passed = set()
    last = previous = None
    adjacent = returns = reusable = hits = invalid = 0
    for key, label, row in zip(keys, labels, rows, strict=True):
        if key is not None:
            if key == previous:
                adjacent += 1
            elif key in seen:
                returns += 1
                reusable += int(
                    last is not None and last[1] == "pass" and last[0] != key and key in passed
                )
            seen.add(key)
        if row["outcome"]:
            last = (key, row["outcome"]["result"])
            if last[1] == "pass":
                passed.add(key)
        elif row["reason"] == "historical-pass":
            hits += 1
            invalid += int(key not in passed or label != "pass")
        elif row["reason"] == "unchanged":
            invalid += int(last != (key, label))
        previous = key
    return dict(
        adjacent=adjacent,
        returns=returns,
        reusable_returns=reusable,
        historical_hits=hits,
        invalid_reuse=invalid,
    )


def timing_table(root, plan, batches):
    with (root / "timing.csv").open(encoding="utf8") as f:
        rows = list(csv.DictReader(f))
    lookup = defaultdict(list)
    expected = []
    for b in batches:
        trace = b["scope"]["trace"]
        for trial in range(plan["repeats"]):
            expected.extend(
                (trace, name, trial, i) for i, name in enumerate(ordered(plan, trace, trial))
            )
    for row, key in zip(rows, expected, strict=True):
        require(
            (row["trace"], row["policy"], int(row["trial"]), int(row["position"])) == key,
            "invalid timing order",
        )
        nums = {k: int(v) for k, v in row.items() if k not in ("trace", "policy")}
        require(min(nums.values()) >= 0, "negative measurement")
        for unit in ("cpu_ns", "wall_ns"):
            overhead = sum(nums[f"{p}_{unit}"] for p in ("observe", "route", "update", "write"))
            require(
                nums["overhead_" + unit] == overhead
                and nums["total_" + unit] == overhead + nums["check_" + unit],
                "invalid time total",
            )
        lookup[key[:2]].append(nums)
    return lookup


def range_stats(numbers, key):
    return {key: median(numbers), key + "_min": min(numbers), key + "_max": max(numbers)}


def economics(base, other, saved):
    overhead = [v / 1e6 for v in other]
    gaps = [(b - a) / 1000 for a, b in zip(base, other, strict=True)]
    return (
        {
            **range_stats(overhead, "overhead_ms"),
            **range_stats(gaps, "delta_us"),
            **range_stats([v / saved for v in gaps] if saved else [0], "threshold_us"),
        }
        if saved
        else {
            **range_stats(overhead, "overhead_ms"),
            **range_stats(gaps, "delta_us"),
            "threshold_us": None,
            "threshold_us_min": None,
            "threshold_us_max": None,
        }
    )


def audit(root):
    plan = load_plan(root / "plan.json")
    meta = json.loads((root / "measurement.json").read_text())
    batches = read_rows(root / "inputs.jsonl")
    logs = read_rows(root / "records.jsonl")
    require(
        meta["engine_hash"] == engine_hash()
        and meta["logical_hash"] == logical_hash(batches, logs)
        and meta["protocol_hash"] == file_hash(root / "protocol.md")
        and meta["config_hash"] == file_hash(root / "plan.json"),
        "measurement hash mismatch",
    )
    timings = timing_table(root, plan, batches)
    results = []
    pairs = []
    matched = {}
    delays = defaultdict(list)
    controls = {
        "historical_cache": "investigation",
        "case_last_only": "stateful",
        "lru_0": "stateful",
    }
    for batch, log, spec in zip(batches, logs, variants(plan), strict=True):
        seed, variant, _, count = spec
        trace = f"{variant}-{seed}"
        events, files = unpack(batch)
        require(
            len(events) == count
            and trace == log["trace"] == events[0].trace
            and batch["seed"] == seed
            and batch["variant"] == variant,
            "scope mismatch",
        )
        truth, _ = reference(events, files)
        require(truth == log["reference"], "reference disagreement")
        labels = [r["result"] for r in truth]
        if variant != "legacy":
            signature = (labels, [e.paths for e in events])
            require(
                matched.setdefault(seed, signature) == signature, "changed paired labels or paths"
            )
        keys = [observe(e, files[e.snapshot]).fingerprint for e in events]
        recorded = log["decisions"]
        require(recorded.keys() == policies(plan).keys(), "policy set mismatch")
        base = recorded["stateful"]

        def overhead(key, trace=trace):
            return [r["overhead_wall_ns"] for r in timings[trace, key]]

        for name, (rule, _) in policies(plan).items():
            rows = recorded[name]
            expected, stats, state = run_policy(plan, batch, events, files, name)
            require(
                rows == expected, f"decision mismatch {trace}/{name} {disagreement(rows, expected)}"
            )
            costs = timings[trace, name]
            size = 0
            if rule in PERSISTENT:
                path = root / "state" / f"{trace}-{name}.json"
                require(json.loads(path.read_text()) == state, "checkpoint mismatch")
                size = path.stat().st_size
            require(
                all(
                    c["state_bytes"] == size
                    and c["peak_keys"] == stats["peak_keys"]
                    and c["bytes_written"] >= size
                    for c in costs
                ),
                "storage mismatch",
            )
            metrics, episodes = score(trace, name, rows, labels, None)
            delays[variant, name].extend(
                e["delay"] for e in episodes if e["eligible"] and e["delay"] is not None
            )
            counts = recurrence(keys, labels, rows)
            require(counts["invalid_reuse"] == 0, f"incorrect reuse {trace}/{name}")
            saved = sum(r["settled"] for r in base) - metrics["checks"]
            for comparator in dict.fromkeys(["stateful", controls.get(name, "stateful")]):
                diff = disagreement(recorded[comparator], rows)
                pairs.append(
                    dict(trace=trace, baseline=comparator, policy=name, events=count, **diff)
                )
                if controls.get(name) == comparator:
                    require(diff["first"] is None, f"control mismatch {trace}/{name} {diff}")
            results.append(
                dict(
                    variant=variant,
                    seed=seed,
                    **metrics,
                    **counts,
                    saved=saved,
                    **disagreement(base, rows),
                    state_bytes=size,
                    bytes_written=costs[0]["bytes_written"],
                    peak_keys=stats["peak_keys"],
                    **economics(overhead("stateful"), overhead(name), saved),
                    **range_stats([r["total_wall_ns"] / 1e6 for r in costs], "total_ms"),
                )
            )
    summary = []
    for variant in ("legacy", *plan["variants"]):
        for name in policies(plan):
            group = [r for r in results if r["variant"] == variant and r["policy"] == name]
            if not group:
                continue
            sums = {
                k: sum(r[k] for r in group)
                for k in (
                    "events",
                    "checks",
                    "saved",
                    "eligible",
                    "detected",
                    "excluded",
                    "missed",
                    "recoveries",
                    "adjacent",
                    "returns",
                    "reusable_returns",
                    "historical_hits",
                    "invalid_reuse",
                    "action_diff",
                    "request_diff",
                    "observed_diff",
                    "state_bytes",
                    "bytes_written",
                )
            }

            def rounds(policy, field="overhead_wall_ns", group=group):
                return [
                    sum(timings[r["trace"], policy][i][field] for r in group)
                    for i in range(plan["repeats"])
                ]

            waits = delays[variant, name]
            summary.append(
                dict(
                    variant=variant,
                    policy=name,
                    **sums,
                    recall=ratio(sums["detected"], sums["eligible"]),
                    delay=median(waits) if waits else None,
                    by_one=ratio(sum(w <= 1 for w in waits), sums["eligible"]),
                    **economics(rounds("stateful"), rounds(name), sums["saved"]),
                    **range_stats([v / 1e6 for v in rounds(name, "total_wall_ns")], "total_ms"),
                )
            )
    return (
        {
            "pairs.csv": csv_text(pairs),
            "metrics.csv": csv_text(results),
            "summary.csv": csv_text(summary),
        },
        summary,
        results,
    )
