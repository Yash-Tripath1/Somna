"""Follow static local imports in already guarded Python sources. Never import the target."""

import ast
from pathlib import PurePosixPath


def imports(raw):
    if raw is None:
        return (), "source unavailable or over 1 MiB"
    try:
        tree = ast.parse(raw)
    except (ValueError, SyntaxError, RecursionError, OverflowError):
        return (), "unparseable source"
    edges = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Name)
            and node.id == "pytest_plugins"
            and isinstance(node.ctx, ast.Store)
        ):
            return (), "pytest plugin declaration"
        if isinstance(node, ast.Import):
            edges.update((0, name.name) for name in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module == "importlib" and any(n.name == "import_module" for n in node.names):
                return (), "dynamic import"
            for alias in node.names:
                # A from-import can name a symbol or a submodule. Include the prefixes.
                parts = [node.module, alias.name if alias.name != "*" else None]
                edges.add((node.level, ".".join(part for part in parts if part)))
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in {"__import__", "exec", "eval"}:
                return (), "dynamic execution"
            if isinstance(func, ast.Attribute) and func.attr in {"import_module", "__import__"}:
                return (), "dynamic import"
    return sorted(edges), None


def resolve(path, edges, sources):
    parent = PurePosixPath(path).parent
    found = set()
    for level, module in edges:
        if level:
            if level > len(parent.parts):
                return set(), "relative import beyond package"
            bases = [parent if level == 1 else parent.parents[level - 2]]
        else:
            bases = [PurePosixPath("."), PurePosixPath("src"), parent]
        for base in bases:
            if level:
                found.add(str(base / "__init__.py"))
            for part in module.split(".") if module else ():
                base /= part
                found.add(str(base) + ".py")
                found.add(str(base / "__init__.py"))
    return found & sources, None


class Discovery:
    def __init__(self, files, bodies):
        self.sources = {p for p in files if p.endswith(".py")}
        self.bodies = bodies
        self.cache = {}

    def follow(self, inputs, pytest):
        pending = sorted(self.sources.intersection(inputs))
        seen = set()
        while pending:
            path = pending.pop()
            if path in seen:
                continue
            seen.add(path)
            if path not in self.cache:
                edges, reason = imports(self.bodies.get(path))
                self.cache[path] = (set(), reason) if reason else resolve(path, edges, self.sources)
            found, reason = self.cache[path]
            if reason:
                return self.sources, f"{path}: {reason}"
            pending.extend(sorted(found - seen))
            for parent in PurePosixPath(path).parents:
                for filename in ("__init__.py", "conftest.py") if pytest else ("__init__.py",):
                    candidate = str(parent / filename)
                    if candidate in self.sources and candidate not in seen:
                        pending.append(candidate)
        return seen, None
