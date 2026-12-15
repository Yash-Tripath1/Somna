"""Data contracts. Only Observation and Memory cross into a policy."""

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal, Protocol


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def save(path: Path, value):
    return path.write_text(
        json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
        newline="\n",
    )


@dataclass(frozen=True)
class Event:
    trace: str
    ordinal: int
    snapshot: str
    parent: str | None
    timestamp: int
    parents: int
    paths: tuple[str, ...]
    changes: tuple[str, ...]


@dataclass(frozen=True)
class Observation:
    ordinal: int
    paths: tuple[str, ...]
    affected: bool
    complete: bool
    fingerprint: str | None
    dependencies: tuple[str, ...]
    provenance: str


@dataclass(frozen=True)
class Evidence:
    ordinal: int
    fingerprint: str | None
    result: str
    digest: str


@dataclass(frozen=True)
class Memory:
    last: Evidence | None = None
    history: tuple[Evidence, ...] = ()
    case: str | None = None
    cached_pass: bool = False


@dataclass(frozen=True)
class Decision:
    action: Literal["run", "skip", "defer"]
    reason: str
    evidence: str | None = None


@dataclass(frozen=True)
class Outcome:
    snapshot: str
    target: str
    result: Literal["pass", "fail", "unknown"]
    reason: str
    version: str

    @property
    def digest(self):
        return digest(asdict(self))


class ActivationPolicy(Protocol):
    def decide(self, observation: Observation, memory: Memory, budget: int | None) -> Decision: ...


class Executor(Protocol):
    def check(self, snapshot: str, target: str) -> Outcome: ...
