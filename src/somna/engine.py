"""One independent session per (trace, policy). No reference labels enter this module."""

import json
from dataclasses import asdict, replace
from time import perf_counter_ns, process_time_ns, sleep
from types import MappingProxyType

from .contract import TARGET, VERSION
from .core import Decision, Evidence, Memory, digest, save
from .policies import CACHES, CASES, PERSISTENT, REGISTRY


def clock():
    return perf_counter_ns(), process_time_ns()


def elapsed(start):
    end = clock()
    return {"wall_ns": end[0] - start[0], "cpu_ns": end[1] - start[1]}


def publish_checkpoint(tmp, path):
    """Windows indexers may briefly hold an open handle across replacements."""
    for attempt in range(7):
        try:
            tmp.replace(path)
            return attempt
        except PermissionError as exc:
            if getattr(exc, "winerror", None) not in (5, 32, 33) or attempt == 6:
                raise
            sleep(0.005 * 2**attempt)


class Session:
    def __init__(self, name, config, seed, trace, *, target=TARGET, version=VERSION):
        self.name = name
        self.trace = trace
        settings = MappingProxyType(
            {
                "period": config["period"],
                "random_probability": config["random_probability"],
                "paths": tuple(config["paths"]),
            }
        )
        self.policy = REGISTRY[name](name, settings, digest(["policy", seed]))
        self.identity = digest([name, config, seed, trace, target, version])
        self._target = target
        self.remaining = config["budget"]["limit"]
        self.last = None
        if name in CACHES:
            self.keys = {}
            self.capacity = config.get("cache_capacity", 4) if name == "bounded_cache" else None
        else:
            self.cases = []
        self.cursor = 0
        self.snapshot = None

    def checkpoint(self):
        # JSON objects are sorted on disk. Use an explicit LRU-to-MRU sequence.
        return {
            k: list(v) if k == "keys" else v
            for k, v in vars(self).items()
            if k not in ("policy", "_target")
        }

    def restore(self, path):
        data = json.loads(path.read_text(encoding="utf8"))
        if data["identity"] != self.identity:
            raise ValueError("checkpoint belongs to another session")
        for key in self.checkpoint():
            setattr(self, key, dict.fromkeys(data[key]) if key == "keys" else data[key])

    def view(self, key=None):
        def evidence(row):
            return Evidence(*(row[k] for k in ("ordinal", "fingerprint", "result", "digest")))

        if self.name in CACHES:
            return Memory(evidence(self.last) if self.last else None, cached_pass=key in self.keys)
        case = self.cases[-1] if self.cases and self.cases[-1]["status"] != "closed" else None
        return Memory(
            evidence(self.last) if self.last else None,
            tuple(evidence(r) for c in self.cases for r in c["history"]),
            case["id"] if case else None,
        )

    def record(self, event, o, outcome):
        item = dict(
            ordinal=event.ordinal,
            snapshot=event.snapshot,
            fingerprint=o.fingerprint,
            version=outcome.version,
            target=outcome.target,
            result=outcome.result,
            digest=outcome.digest,
        )
        self.last = item
        if self.name in CACHES and outcome.result == "pass" and o.complete and o.fingerprint:
            self.touch(o.fingerprint)
        if self.name not in CASES:
            return None
        if not self.cases or self.cases[-1]["status"] == "closed":
            self.cases.append(
                dict(
                    id=f"{self.trace}-C{len(self.cases) + 1}",
                    target=self._target,
                    last_verified=None,
                    history=[],
                )
            )
        case = self.cases[-1]
        case["history"].append(item)
        case["status"] = {"pass": "closed", "fail": "open", "unknown": "unverified"}[outcome.result]
        if outcome.result != "unknown":
            case["last_verified"] = event.snapshot
        return case["id"]

    def touch(self, key):
        if self.capacity is not None:
            self.keys.pop(key, None)
        self.keys[key] = None
        if self.capacity is not None and len(self.keys) > self.capacity:
            del self.keys[next(iter(self.keys))]

    def step(self, event, o, checker, state_path=None, *, profile=None):
        start = clock()
        if (
            event.trace != self.trace
            or event.ordinal != self.cursor + 1
            or o.ordinal != event.ordinal
            or (self.cursor and event.parent != self.snapshot)
        ):
            raise ValueError("out of sequence")
        view = self.view(o.fingerprint)
        decision = self.policy.decide(o, view, self.remaining)
        if not isinstance(decision, Decision) or decision.action not in ("run", "skip", "defer"):
            raise ValueError("invalid policy decision")
        requested = int(decision.action == "run")
        if requested and self.remaining == 0:
            decision = replace(decision, action="defer", reason="quota")
        reserved = int(decision.action == "run" and checker is not None)
        if reserved and self.remaining is not None:
            self.remaining -= 1
        route = elapsed(start)
        check = {"wall_ns": 0, "cpu_ns": 0}
        outcome = None
        case = view.case
        if reserved:
            start = clock()
            outcome = checker.check(event.snapshot, self._target)
            check = elapsed(start)
        start = clock()
        if outcome:
            case = self.record(event, o, outcome)
        elif decision.action == "skip" and self.name == "bounded_cache" and view.cached_pass:
            self.touch(o.fingerprint)
        self.cursor, self.snapshot = event.ordinal, event.snapshot
        if profile is not None:
            profile["update"] = elapsed(start)
            writing = clock()
        written = 0
        if state_path and self.name in PERSISTENT:
            tmp = state_path.with_suffix(".tmp")
            written = save(tmp, self.checkpoint())
            retries = publish_checkpoint(tmp, state_path)
        if profile is not None:
            profile["retries"] = retries if written else 0
            profile["write"] = elapsed(writing) if written else {"wall_ns": 0, "cpu_ns": 0}
            profile["bytes"] = written  # save uses ASCII-escaped JSON and LF
        memory = elapsed(start)
        return dict(
            trace=event.trace,
            ordinal=event.ordinal,
            policy=self.name,
            **asdict(decision),
            case=case,
            outcome=asdict(outcome) if outcome else None,
            estimate=requested,
            reserved=reserved,
            settled=int(outcome is not None),
            remaining=self.remaining,
            unit="check",
            route=route,
            check=check,
            memory=memory,
        )
