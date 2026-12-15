"""A small data language. No imports, shell parsing or execution of repository code."""

import json
import re
from dataclasses import dataclass

from .core import Observation, Outcome, digest

TARGET = "README.md"
VERSION = "contract-consistency/1"
NAME = r"[A-Za-z][A-Za-z0-9_-]*"


def command(files):
    lines = [s for s in (files.get(TARGET) or "").splitlines() if s.startswith("somna-example:")]
    if len(lines) != 1 or not re.fullmatch(rf"somna-example: {NAME}( --{NAME})*", lines[0]):
        raise ValueError("missing or unsupported example")
    _, name, *flags = lines[0].split()
    return name, {f[2:] for f in flags}


def module(files, path):
    text = files.get(path)
    if text is None:
        raise ValueError("missing, binary or unsupported module")
    try:
        obj = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ValueError("malformed module") from exc
    if (
        not isinstance(obj, dict)
        or obj.keys() != {"exports", "requires"}
        or any(
            not isinstance(items, list)
            or any(not isinstance(x, str) or not re.fullmatch(NAME, x) for x in items)
            for items in obj.values()
        )
    ):
        raise ValueError("unsupported module syntax")
    return obj


def observe(event, files, previous=None, version=VERSION, target=TARGET):
    """Fingerprint bytes of the current closure. Inspect both sides for invalidation."""
    dependencies = {target}
    complete = False
    fingerprint = None
    try:
        if target != TARGET:
            raise ValueError("unsupported target")
        entry, _ = command(files)
        todo = [entry]
        while todo:
            path = f"modules/{todo.pop()}.json"
            if path in dependencies:
                continue
            dependencies.add(path)
            todo.extend(module(files, path)["requires"])
        fingerprint = digest([version, target, {p: files[p] for p in dependencies}])
        complete = True
    except ValueError:
        pass
    affected = (
        not complete
        or previous is None
        or not previous.complete
        or not dependencies.union(previous.dependencies).isdisjoint(event.paths)
    )
    return Observation(
        event.ordinal,
        event.paths,
        affected,
        complete,
        fingerprint,
        tuple(sorted(dependencies)),
        version,
    )


@dataclass
class ContractChecker:
    snapshots: dict

    def check(self, snapshot, target=TARGET):
        def result(value, reason):
            return Outcome(snapshot, target, value, reason, VERSION)

        if target != TARGET:
            return result("unknown", "unsupported target")
        files = self.snapshots[snapshot]
        try:
            entry, needed = command(files)
            visited = set()
            stack = [entry]
            exports = set()
            while stack:
                name = stack.pop()
                if name in visited:
                    continue
                visited.add(name)
                path = f"modules/{name}.json"
                if path not in files:
                    return result("fail", "missing declared module")
                spec = module(files, path)
                stack.extend(spec["requires"])
                exports.update(spec["exports"])
        except ValueError as exc:
            return result("unknown", str(exc))
        if needed - exports:
            return result("fail", "missing declared flag")
        return result("pass", "declared flags available")
