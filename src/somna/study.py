"""Freeze inputs, seal policy decisions, then run exhaustive checks and score."""

import csv
import hashlib
import json
import platform
import sys
from dataclasses import asdict, replace
from importlib.metadata import version
from pathlib import Path

import yaml

from .config import validate_config
from .contract import TARGET, VERSION, ContractChecker, observe
from .core import Event, Observation, Outcome, canonical, digest, save
from .engine import Session, clock, elapsed
from .evaluation import score, summarize
from .sources import generate, history, read_inputs

TIMERS = ("route", "check", "memory")
LOGS = ("events", "decisions", "reference_outcomes")


def write_rows(path, rows):
    with path.open("x", encoding="utf8", newline="\n") as stream:
        for row in rows:
            stream.write(canonical(row) + "\n")


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]


def csv_text(rows, columns=()):
    import io

    stream = io.StringIO(newline="")
    writer = csv.DictWriter(
        stream, fieldnames=list(rows[0]) if rows else columns, lineterminator="\n"
    )
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {
                k: canonical(v) if isinstance(v, (list, tuple, dict)) else "NA" if v is None else v
                for k, v in row.items()
            }
        )
    return stream.getvalue()


def logical_hash(events, decisions, refs):
    def strip(rows):
        return [{k: v for k, v in r.items() if k not in (*TIMERS, "timing")} for r in rows]

    return digest([strip(events), strip(decisions), strip(refs)])


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hashes(root):
    return {
        p.relative_to(root).as_posix(): file_hash(p)
        for p in sorted(root.rglob("*"))
        if p.is_file() and p != root / "manifest.json"
    }


def source_hash():
    return digest(
        {p.name: p.read_text(encoding="utf8") for p in sorted(Path(__file__).parent.glob("*.py"))}
    )


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


class Recorded:
    """Reconstruct only paid observations during audit."""

    def __init__(self, row):
        self.row = row

    def check(self, snapshot, target):
        require(self.row is not None, "missing paid outcome")
        result = Outcome(**self.row)
        require(
            (snapshot, target, VERSION) == (result.snapshot, result.target, result.version),
            "wrong evidence scope",
        )
        return result


def evaluate(config, scopes, events, decisions, refs, root):
    metrics = []
    spans = []
    checked = config["checker"] is not None
    traces = (
        [f"seed-{seed}" for seed in config["seeds"]]
        if config["source"] == "synthetic_git"
        else ["local"]
    )
    require([s["trace"] for s in scopes] == traces, "wrong traces")
    n = len(events)
    require(
        n == sum(s["count"] for s in scopes)
        and len(decisions) == n * len(config["policies"])
        and len(refs) == n * int(checked),
        "unexpected log length",
    )
    cursor = 0
    offset = 0
    for scope, seed in zip(scopes, config["seeds"], strict=True):
        trace = scope["trace"]
        end = cursor + scope["count"]
        batch = events[cursor:end]
        truth = refs[cursor:end]
        labels = []
        parent = scope["base"]
        parsed = []
        for i, item in enumerate(batch, 1):
            e = Event(**item["event"])
            o = Observation(**item["observation"])
            o = replace(o, paths=tuple(o.paths), dependencies=tuple(o.dependencies))
            require(
                e.trace == trace
                and e.ordinal == i == o.ordinal
                and e.parent == parent
                and tuple(e.paths) == o.paths
                and (e.parents > 0) == (e.parent is not None)
                and o.complete == (o.fingerprint is not None)
                and o.provenance == VERSION,
                "invalid event ancestry",
            )
            parsed.append((e, o))
            parent = e.snapshot
            if checked:
                ref = truth[i - 1]
                outcome = Recorded(ref["outcome"]).check(e.snapshot, TARGET)
                require(
                    ref["ordinal"] == i
                    and ref["trace"] == trace
                    and outcome.result in ("pass", "fail", "unknown"),
                    "invalid reference",
                )
                labels.append(outcome.result)
        require(
            parent == scope["head"] and batch[0]["event"]["snapshot"] == scope["first"],
            "invalid endpoints",
        )
        require(
            scope["root"] == (scope["base"] is None)
            and scope["truncated"] != scope["root"]
            and scope["merges"] == sum(e.parents > 1 for e, _ in parsed),
            "invalid scope",
        )
        require(
            len(batch) == config["commits"]
            if config["source"] == "synthetic_git"
            else 0 < len(batch) <= config["commits"],
            "incorrect count",
        )
        for name in config["policies"]:
            session = Session(name, config, seed, trace)
            rows = decisions[offset : offset + len(batch)]
            offset += len(batch)
            for i, ((e, o), r) in enumerate(zip(parsed, rows, strict=True)):
                expected = session.step(e, o, Recorded(r["outcome"]) if checked else None)
                for k, v in expected.items():
                    if k not in TIMERS:
                        require(r[k] == v, f"invalid {k} at {trace}/{name}/{i + 1}")
                    else:
                        require(
                            all(
                                type(r[k][key]) is int and r[k][key] >= 0
                                for key in ("wall_ns", "cpu_ns")
                            ),
                            "invalid timing",
                        )
                if r["outcome"]:
                    require(r["outcome"] == truth[i]["outcome"], "inconsistent paid outcome")
            if name in ("stateful", "investigation"):
                state = json.loads((root / f"state/{trace}-{name}.json").read_text(encoding="utf8"))
                require(session.checkpoint() == state, "state mismatch")
            result, episodes = score(
                trace, name, rows, labels if checked else None, [b["timing"] for b in batch]
            )
            result["state_bytes"] = (
                (root / f"state/{trace}-{name}.json").stat().st_size
                if name in ("stateful", "investigation")
                else 0
            )
            metrics.append(result)
            spans.extend(episodes)
        cursor = end
    return metrics, spans, summarize(metrics, spans)


def exports(events, decisions, refs, metrics, spans, summary):
    keys = (
        "trace",
        "policy",
        "ordinal",
        "action",
        "reason",
        "estimate",
        "reserved",
        "settled",
        "remaining",
        "unit",
    )
    ledger = [{k: r[k] for k in keys} for r in decisions]
    return {
        "events.csv": csv_text(
            [{**x["event"], "observation": x["observation"], "timing": x["timing"]} for x in events]
        ),
        "decisions.csv": csv_text(decisions),
        "reference_outcomes.csv": csv_text(refs, ("trace", "ordinal", "outcome", "timing")),
        "episodes.csv": csv_text(
            spans,
            (
                "trace",
                "policy",
                "start",
                "end",
                "left_censored",
                "right_censored",
                "eligible",
                "first",
                "delay",
            ),
        ),
        "ledger.csv": csv_text(ledger),
        "metrics.csv": csv_text(metrics),
        "tables/comparison.csv": csv_text(summary),
    }


def validate(root):
    m = json.loads((root / "manifest.json").read_text(encoding="utf8"))
    require(
        m["schema_version"] == 1 and m["hashes"] == hashes(root),
        "missing, changed or unexpected file",
    )
    cfg = validate_config(yaml.safe_load((root / "configuration.yaml").read_text(encoding="utf8")))
    require(digest(cfg) == m["config_digest"], "configuration mismatch")
    logs = [read_rows(root / f"{name}.jsonl") for name in LOGS]
    require(logical_hash(*logs) == m["logical_hash"], "logical hash mismatch")
    require(
        m["checker"] == cfg["checker"] and m["source_hash"] == source_hash(),
        "checker or source version mismatch",
    )
    for unit in ("wall_ns", "cpu_ns"):
        require(
            m["reference_" + unit] == sum(r["timing"][unit] for r in logs[2]),
            "reference timing mismatch",
        )
    scores = evaluate(cfg, m["scopes"], *logs, root)
    for name, content in exports(*logs, *scores).items():
        require((root / name).read_bytes() == content.encode(), f"{name} disagrees with logs")
    require(
        scores[-1] == json.loads((root / "summary.json").read_text(encoding="utf8")),
        "summary mismatch",
    )
    return m


def run(config, root, repo=None, example=None):
    from .report import render

    validate_config(config)
    root.mkdir(parents=True, exist_ok=False)
    for folder in ("state", "figures", "tables"):
        (root / folder).mkdir()
    (root / "configuration.yaml").write_text(
        yaml.safe_dump(config, sort_keys=False), encoding="utf8"
    )
    events, decisions, refs, scopes = [], [], [], []
    frozen = {}
    for seed in config["seeds"]:
        name = "local" if repo else f"seed-{seed}"
        if repo is None:
            import tempfile

            with tempfile.TemporaryDirectory() as folder:
                path = example or Path(folder) / name
                generate(path, seed, config["commits"], config["modules"])
                trace = prepare(path, name, config["commits"], frozen, events)
        else:
            trace = prepare(repo, name, config["commits"], frozen, events)
        scopes.append(trace.scope())
        checker = ContractChecker(frozen) if config["checker"] else None
        batch = events[-len(trace.events) :]
        for policy in config["policies"]:
            session = Session(policy, config, seed, name)
            for e, item in zip(trace.events, batch, strict=True):
                o = Observation(**item["observation"])
                decisions.append(session.step(e, o, checker, root / f"state/{name}-{policy}.json"))
    write_rows(root / "events.jsonl", events)
    write_rows(root / "decisions.jsonl", decisions)
    if config["checker"]:
        reference = ContractChecker(frozen)
        for item in events:
            event = item["event"]
            start = clock()
            outcome = reference.check(event["snapshot"], TARGET)
            refs.append(
                dict(
                    trace=event["trace"],
                    ordinal=event["ordinal"],
                    outcome=asdict(outcome),
                    timing=elapsed(start),
                )
            )
    write_rows(root / "reference_outcomes.jsonl", refs)
    # Parse the persisted records for identical field ordering on validation.
    logs = [read_rows(root / f"{name}.jsonl") for name in LOGS]
    scores = evaluate(config, scopes, *logs, root)
    save(root / "summary.json", scores[-1])
    for name, content in exports(*logs, *scores).items():
        (root / name).write_bytes(content.encode())
    manifest = dict(
        schema_version=1,
        config_digest=digest(config),
        source_hash=source_hash(),
        logical_hash=logical_hash(*logs),
        scopes=scopes,
        checker=config["checker"],
        python=sys.version.split()[0],
        platform=platform.system() + " " + platform.machine(),
        dependencies={p: version(p) for p in ("pyyaml", "matplotlib", "numpy", "somna")},
        timers="perf_counter_ns and process_time_ns; observation shared, charged once per policy",
        reference_wall_ns=sum(r["timing"]["wall_ns"] for r in refs),
        reference_cpu_ns=sum(r["timing"]["cpu_ns"] for r in refs),
    )
    render(root, config, manifest, *logs, *scores)
    manifest["hashes"] = hashes(root)
    save(root / "manifest.json", manifest)
    return manifest


def prepare(repo, name, limit, frozen, events):
    start = clock()
    trace = history(repo, name, limit)
    discovery = elapsed(start)
    previous = None
    for e in trace.events:
        start = clock()
        files = read_inputs(repo, e.snapshot)
        frozen[e.snapshot] = files
        o = observe(e, files, previous)
        timing = elapsed(start)
        if previous is None:
            for unit in timing:
                timing[unit] += discovery[unit]
        events.append(dict(event=asdict(e), observation=asdict(o), timing=timing))
        previous = o
    return trace
