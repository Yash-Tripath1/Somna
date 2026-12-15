"""One static PEP 621 task. No project import, evaluation or code execution."""

import ast
import hashlib
import keyword
import platform
import re
import tomllib
from dataclasses import dataclass
from functools import cached_property

from .core import Outcome, digest
from .objects import Unsupported

CHECKER = "entry/1"
KEYS = ("K0", "K1", "K1-AST")
NAME = r"[a-zA-Z_][a-zA-Z_0-9]*"
NOT_APPLICABLE = "not applicable"


def declaration(raw, target):
    if raw is None:
        return None
    try:
        project = tomllib.loads(raw.decode("utf8")).get("project", {})
    except (ValueError, RecursionError) as exc:
        raise Unsupported("invalid TOML") from exc
    if not isinstance(project, dict):
        raise Unsupported("invalid project")
    dynamic = project.get("dynamic", [])
    if (
        not isinstance(dynamic, list)
        or any(not isinstance(d, str) for d in dynamic)
        or "scripts" in dynamic
    ):
        raise Unsupported("dynamic or invalid scripts")
    scripts = project.get("scripts", {})
    if not isinstance(scripts, dict):
        raise Unsupported("invalid scripts")
    if target not in scripts:
        return None
    binding = scripts[target]
    if (
        not isinstance(binding, str)
        or not re.fullmatch(rf"{NAME}(?:\.{NAME}){{0,11}}:{NAME}", binding)
        or any(keyword.iskeyword(x) for x in re.split("[.:]", binding))
    ):
        raise Unsupported("unsupported binding")
    return binding


@dataclass
class Entry:
    target: str
    layout: str
    manifest_mode: str | None = None
    manifest: bytes | None = None
    binding: str | None = None
    paths: tuple = ()
    source: bytes | None = None
    problem: str | None = None

    @classmethod
    def load(cls, snapshot, spec):
        item = cls(spec["target"], spec["layout"])
        try:
            item.manifest_mode, item.manifest = snapshot.file("pyproject.toml")
            item.binding = declaration(item.manifest, item.target)
            if item.binding:
                stem = item.layout + "/" + item.binding.split(":")[0].replace(".", "/")
                candidates = [
                    (path, *snapshot.file(path)) for path in (stem + ".py", stem + "/__init__.py")
                ]
                item.paths = tuple((path, mode) for path, mode, _ in candidates)
                present = [raw for _, _, raw in candidates if raw is not None]
                if len(present) > 1:
                    raise Unsupported("ambiguous layout")
                item.source = present[0] if present else None
        except Unsupported as exc:
            item.problem = str(exc)
        return item

    @cached_property
    def tree(self):
        try:
            return ast.parse(self.source)
        except (SyntaxError, ValueError, RecursionError, LookupError, OverflowError):
            return None

    def key(self, strategy, version=CHECKER):
        if strategy not in KEYS:
            raise ValueError("unknown key")
        if self.problem or not self.binding:
            return None
        manifest = hashlib.sha256(self.manifest).hexdigest() if strategy == "K0" else self.binding
        module = None
        if self.source is not None:
            if strategy == "K1-AST":
                if self.tree is None:
                    return None
                try:
                    module = ast.dump(self.tree, include_attributes=False)
                except (ValueError, RecursionError):
                    return None
            else:
                module = hashlib.sha256(self.source).hexdigest()
        return digest(
            [
                strategy,
                version,
                platform.python_version(),
                self.target,
                self.layout,
                "pyproject.toml",
                self.manifest_mode,
                manifest,
                self.paths,
                module,
            ]
        )

    def check(self, snapshot, target):
        def outcome(result, reason):
            return Outcome(snapshot, target, result, reason, CHECKER)

        if target != self.target or self.problem:
            return outcome("unknown", self.problem or "different target")
        if self.binding is None:
            return outcome("unknown", NOT_APPLICABLE)
        if self.source is None:
            return outcome("fail", "module absent")
        if self.tree is None:
            return outcome("unknown", "invalid Python")
        name = self.binding.split(":")[1]
        for node in self.tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
                return outcome("pass", "direct declaration found")
        return outcome("fail", "callable absent")
