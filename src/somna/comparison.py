"""Prospective comparison of Git invalidation, projection and pass history."""

import json
import platform
import random
import time
from dataclasses import asdict
from pathlib import Path
from statistics import median

from .core import Evidence, Memory, Observation, digest, save
from .entry import CHECKER, NOT_APPLICABLE, Entry, declaration
from .objects import Snapshot, Unsupported, discover, reader
from .policies import REGISTRY
from .sources import git
from .study import require

ARMS = ("exhaustive", "git", "projected", "history")
PLAN = Path("experiments/comparison/plan.json")


def source_hash():
    """Bind artifacts to study logic independently of the local receipt CLI."""
    modules = ("comparison", "core", "entry", "objects", "policies", "sources", "study")
    return digest(
        {
            name: Path(__file__).with_name(name + ".py").read_text(encoding="utf8")
            for name in modules
        }
    )


def ordering(plan, trial):
    names = list(ARMS)
    random.Random(plan["order_seed"] + trial).shuffle(names)
    return names


class Resolver:
    """One manifest slot scoped to a single target and arm."""

    def __init__(self, spec):
        self.spec = spec
        self.slot = None

    def resolve(self, view, projected):
        item = Entry(self.spec["target"], self.spec["layout"])
        try:
            mode, oid = view.locate("pyproject.toml")
            if not oid:
                self.slot = None
                return item, None, None
            if self.slot is None or self.slot[:2] != (mode, oid):
                self.slot = None
                raw = view.read(oid, "blob", view.plan["max_blob_bytes"])
                self.slot = (mode, oid, declaration(raw, item.target))
            item.binding = self.slot[2]
            if not item.binding:
                return item, None, None
            stem = item.layout + "/" + item.binding.partition(":")[0].replace(".", "/")
            paths = [(p, *view.locate(p)) for p in (stem + ".py", stem + "/__init__.py")]
            present = [blob for _, _, blob in paths if blob]
            if len(present) > 1:
                raise Unsupported("ambiguous layout")
            key = digest(
                [
                    "binding" if projected else "exact",
                    CHECKER,
                    platform.python_version(),
                    item.target,
                    item.layout,
                    mode,
                    item.binding if projected else oid,
                    paths,
                ]
            )
            return item, key, present[0] if present else None
        except Unsupported as exc:
            item.problem = str(exc)
            return item, None, None


def replay(repo, spec, plan, arm):
    start = time.perf_counter_ns()
    events = discover(repo, spec)
    resolver = Resolver(spec)
    rule = "historical_cache" if arm == "history" else "stateful"
    policy = REGISTRY[rule](rule, {}, 0)
    passes = {}
    last = None
    rows = []
    with reader(repo) as fetch:
        blobs = 0

        def read(oid, kind, limit):
            nonlocal blobs
            blobs += int(kind == "blob")
            return fetch(oid, kind, limit)

        for event, root in events:
            before = blobs
            view = Snapshot(read, root, plan)
            key = source = module = None
            reason = "always"
            if arm == "exhaustive":
                item = Entry.load(view, spec)
            else:
                item, key, module = resolver.resolve(view, arm != "git")
                obs = Observation(event.ordinal, (), True, bool(key), key, (), CHECKER)
                decision = policy.decide(obs, Memory(last, cached_pass=key in passes), None)
                reason = decision.reason
                if decision.action == "skip":
                    source = passes[key] if reason == "historical-pass" else last.ordinal
            outcome = None
            if source is None:
                if module:
                    try:
                        item.source = read(module, "blob", plan["max_blob_bytes"])
                    except Unsupported as exc:
                        item.problem = str(exc)
                        key = None
                        reason = "incomplete"
                result = item.check(event.snapshot, spec["target"])
                outcome = asdict(result)
                if arm != "exhaustive":
                    last = Evidence(event.ordinal, key, result.result, result.digest)
                    if result.result == "pass" and arm == "history":
                        passes[key] = event.ordinal
            rows.append(
                dict(
                    commit=event.snapshot,
                    key=key,
                    reason=reason,
                    source=source,
                    outcome=outcome,
                    blobs=blobs - before,
                )
            )
    return rows, time.perf_counter_ns() - start


def reference(repo, spec, plan):
    rows = []
    with reader(repo) as read:
        for event, root in discover(repo, spec):
            item = Entry.load(Snapshot(read, root, plan), spec)
            outcome = item.check(event.snapshot, spec["target"])
            rows.append(dict(outcome=asdict(outcome), K0=item.key("K0"), K1=item.key("K1")))
    return rows


def labels(ref):
    return [
        "na" if r["outcome"]["reason"] == NOT_APPLICABLE else r["outcome"]["result"] for r in ref
    ]


def audit_arm(rows, ref, arm):
    """Use eager byte keys and paid indexes, independent of Resolver and policy objects."""
    key_type = "K0" if arm == "git" else "K1"
    forward, backward, passes = {}, {}, {}
    last = None
    truth = labels(ref)
    checks = onsets = censored = hits = 0
    for i, (row, expected) in enumerate(zip(rows, ref, strict=True)):
        require(row["commit"] == expected["outcome"]["snapshot"], "wrong snapshot")
        key = expected[key_type]
        source = None
        reason = "always"
        if arm == "exhaustive":
            require(row["key"] is None, "unexpected key")
        else:
            actual = row["key"]
            require(
                (key is None) == (actual is None)
                and forward.setdefault(key, actual) == actual
                and backward.setdefault(actual, key) == key,
                "key partition mismatch",
            )
            if key is None:
                reason = "incomplete"
            elif last is None or truth[last] not in ("pass", "fail"):
                reason = "unverified"
            elif key == ref[last][key_type]:
                source, reason = last, "unchanged"
            elif arm == "history" and truth[last] == "pass" and key in passes:
                source, reason = passes[key], "historical-pass"
            else:
                reason = "changed"
        require(row["reason"] == reason, "wrong reason")
        if source is None:
            require(
                row["source"] is None and row["outcome"] == expected["outcome"],
                "missing or wrong paid verdict",
            )
            last = i
            checks += 1
            if truth[i] == "pass":
                passes[key] = i
        else:
            require(
                row["source"] == source + 1
                and row["outcome"] is None
                and truth[i] in ("pass", "fail")
                and truth[source] == truth[i],
                "invalid reuse",
            )
        if truth[i] == "fail" and (not i or truth[i - 1] != "fail"):
            if i and truth[i - 1] == "pass":
                onsets += 1
                hits += source is None
            else:
                censored += 1
    return dict(
        checks=checks,
        skips=len(rows) - checks,
        invalid=0,
        eligible=onsets,
        detected=hits,
        censored=censored,
        blobs=sum(r["blobs"] for r in rows),
        historical=sum(r["reason"] == "historical-pass" for r in rows),
    )


def summarize(data, plan):
    ref = data["reference"]
    truth = labels(ref)
    report = dict(labels={k: truth.count(k) for k in ("pass", "fail", "unknown", "na")}, arms={})
    require(len(data["rounds"]) == plan["rounds"], "round count")
    for i, trial in enumerate(data["rounds"]):
        require(
            trial["order"] == ordering(plan, i)
            and set(trial["ns"]) == set(ARMS)
            and all(type(v) is int and v > 0 for v in trial["ns"].values()),
            "invalid round",
        )
    for j, arm in enumerate(ARMS):
        stats = audit_arm(data["events"][arm], ref, arm)
        times = [t["ns"][arm] / 1e6 for t in data["rounds"]]
        stats["median_ms"] = round(median(times), 3)
        if j:
            base = ARMS[j - 1]
            diffs = [(t["ns"][arm] - t["ns"][base]) / 1e6 for t in data["rounds"]]
            stats.update(
                saved=report["arms"][base]["checks"] - stats["checks"],
                delta_ms=[round(x, 3) for x in (min(diffs), median(diffs), max(diffs))],
                wins=sum(x < 0 for x in diffs),
            )
        report["arms"][arm] = stats
    report["logical_hash"] = digest([plan, data["name"], ref, data["events"]])
    return report


def compare(repo, plan, name, dest):
    spec = plan["sources"][name]
    dest.mkdir(parents=True)
    data = dict(
        name=name,
        plan=digest(plan),
        code=source_hash(),
        python=platform.python_version(),
        platform=platform.platform(),
        git=git(repo, "--version").decode().strip(),
        events={},
        rounds=[],
    )
    for i in range(plan["rounds"]):
        trial = dict(order=ordering(plan, i), ns={})
        for arm in trial["order"]:
            rows, ns = replay(repo, spec, plan, arm)
            require(data["events"].setdefault(arm, rows) == rows, "non-repeatable arm")
            trial["ns"][arm] = ns
        data["rounds"].append(trial)
    data["reference"] = reference(repo, spec, plan)
    save(dest / "comparison.json", data)
    report = summarize(data, plan)
    save(dest / "summary.json", report)
    return report


def verify(repo, plan, dest):
    data = json.loads((dest / "comparison.json").read_text(encoding="utf8"))
    require(
        data["plan"] == digest(plan) and data["code"] == source_hash(), "design or code mismatch"
    )
    spec = plan["sources"][data["name"]]
    require(data["reference"] == reference(repo, spec, plan), "reference mismatch")
    for arm in ARMS:
        require(data["events"][arm] == replay(repo, spec, plan, arm)[0], "event mismatch")
    report = summarize(data, plan)
    require(report == json.loads((dest / "summary.json").read_text()), "summary mismatch")
    return report
