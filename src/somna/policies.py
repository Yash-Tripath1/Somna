"""Pure routing rules with event-indexed random draws for restartability."""

import random
import re
from fnmatch import fnmatchcase

from .core import Decision, Memory, Observation


def choose(run, reason):
    return Decision("run" if run else "skip", reason)


class Rule:
    def __init__(self, name, config, seed):
        self.name = name
        self.config = config
        self.seed = seed

    def decide(self, observation: Observation, memory: Memory, budget: int | None):
        o = observation
        match self.name:
            case "always" | "never":
                return choose(self.name == "always", self.name)
            case "random":
                draw = random.Random(f"policy:{self.seed}:{o.ordinal}").random()
                return choose(draw < self.config["random_probability"], "bernoulli")
            case "periodic":
                return choose((o.ordinal - 1) % self.config["period"] == 0, "periodic")
            case "paths":
                hit = any(
                    fnmatchcase(path, pattern)
                    for path in o.paths
                    for pattern in self.config["paths"]
                )
                return choose(o.ordinal == 1 or hit, "initial" if o.ordinal == 1 else "path-filter")
            case "dependency":
                return choose(o.affected, "closure" if o.complete else "incomplete")
            case "stateful" | "investigation" | "case_last_only":
                if not o.complete or not o.fingerprint:
                    return choose(True, "incomplete")
                if not memory.last or memory.last.result == "unknown":
                    return choose(True, "unverified")
                if memory.last.fingerprint == o.fingerprint:
                    return Decision("skip", "unchanged", memory.last.digest)
                # A failure may belong to a new episode. Only reuse historical passes.
                if self.name == "investigation" and memory.last.result == "pass":
                    for item in reversed(memory.history):
                        if item.result == "pass" and item.fingerprint == o.fingerprint:
                            return Decision("skip", "historical-pass", item.digest)
                return choose(True, "changed")
            case _:
                raise ValueError("unknown rule")


class PassCache:
    """Only the current lookup and last paid evidence are visible."""

    def __init__(self, name, config, seed):
        pass

    def decide(self, observation, memory, budget):
        if not observation.complete or not observation.fingerprint:
            return choose(True, "incomplete")
        last = memory.last
        if last is None or last.result == "unknown":
            return choose(True, "unverified")
        if observation.fingerprint == last.fingerprint:
            return Decision("skip", "unchanged", last.digest)
        if last.result == "pass" and memory.cached_pass:
            return Decision("skip", "historical-pass", observation.fingerprint)
        return choose(True, "changed")


REGISTRY = dict.fromkeys(
    ("always", "never", "random", "periodic", "paths", "dependency", "stateful", "investigation"),
    Rule,
)
LEGACY = tuple(REGISTRY)
CACHES = {"historical_cache", "bounded_cache"}
CASES = {"investigation", "case_last_only"}
PERSISTENT = CASES | CACHES | {"stateful"}
REGISTRY.update(historical_cache=PassCache, bounded_cache=PassCache, case_last_only=Rule)


def register(name, factory):
    if not re.fullmatch("[a-z][a-z0-9_-]*", name):
        raise ValueError("invalid policy name")
    if name in REGISTRY:
        raise ValueError("duplicate policy")
    REGISTRY[name] = factory
