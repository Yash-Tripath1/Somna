"""One independent session per (trace, policy). No reference labels enter this module."""

import json
from dataclasses import asdict, replace
from time import perf_counter_ns, process_time_ns
from types import MappingProxyType

from .contract import TARGET, VERSION
from .core import Decision, Evidence, Memory, digest, save
from .policies import REGISTRY


def clock():
    return perf_counter_ns(), process_time_ns()


def elapsed(start):
    end = clock()
    return {"wall_ns": end[0] - start[0], "cpu_ns": end[1] - start[1]}


class Session:
    def __init__(self, name, config, seed, trace):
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
        self.identity = digest([name, config, seed, trace, TARGET, VERSION])
        self.remaining = config["budget"]["limit"]
        self.last = None
        self.cases = []
        self.cursor = 0
        self.snapshot = None

    def checkpoint(self):
        return {k: v for k, v in vars(self).items() if k != "policy"}

    def restore(self, path):
        data = json.loads(path.read_text(encoding="utf8"))
        if data["identity"] != self.identity:
            raise ValueError("checkpoint belongs to another session")
        for key in self.checkpoint():
            setattr(self, key, data[key])

    def view(self):
        def evidence(row):
            return Evidence(*(row[k] for k in ("ordinal", "fingerprint", "result", "digest")))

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
        if self.name != "investigation":
            return None
        if not self.cases or self.cases[-1]["status"] == "closed":
            self.cases.append(
                dict(
                    id=f"{self.trace}-C{len(self.cases) + 1}",
                    target=TARGET,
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

    def step(self, event, o, checker, state_path=None):
        start = clock()
        if (
            event.trace != self.trace
            or event.ordinal != self.cursor + 1
            or o.ordinal != event.ordinal
            or (self.cursor and event.parent != self.snapshot)
        ):
            raise ValueError("out of sequence")
        view = self.view()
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
            outcome = checker.check(event.snapshot, TARGET)
            check = elapsed(start)
        start = clock()
        if outcome:
            case = self.record(event, o, outcome)
        self.cursor, self.snapshot = event.ordinal, event.snapshot
        if state_path and self.name in ("stateful", "investigation"):
            tmp = state_path.with_suffix(".tmp")
            save(tmp, self.checkpoint())
            tmp.replace(state_path)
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
