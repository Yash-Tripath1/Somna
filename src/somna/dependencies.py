"""Inspect declarations and local distribution metadata without importing project code."""

import os
import re
import stat
import tomllib
from collections import deque
from dataclasses import dataclass, field
from email.parser import Parser
from pathlib import Path

from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import Version


def local(root, name):
    """Reject links, Windows reparse points and paths outside the checkout."""
    path = Path(name)
    if path.anchor or ".." in path.parts or ":" in str(path):
        raise ValueError("use a relative path within the checkout")
    here = root
    for part in path.parts:
        here /= part
        try:
            info = here.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
            raise ValueError("linked files or directories are unsupported")
    return here


def read(root, name, limit=512_000):
    path = local(root, name)
    if not path.is_file():
        raise ValueError("expected a regular input file")
    with path.open("rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError("input exceeds the inspection limit")
    return data.decode("utf-8-sig")


@dataclass
class Scan:
    python: str = ""
    installed: dict = field(default_factory=dict)
    checked: set = field(default_factory=set)
    issues: list = field(default_factory=list)
    gaps: list = field(default_factory=list)

    def check_python(self, name, spec):
        if spec and not SpecifierSet(spec).contains(self.python):
            self.issues.append(f"{name} needs Python {spec}, found {self.python}")


def environment(root, scan):
    cfg = read(root, ".venv/pyvenv.cfg", 16384)
    found = re.search(r"(?m)^version(?:_info)?\s*=\s*(\d+\.\d+\.\d+)", cfg)
    if not found:
        raise ValueError("cannot identify .venv Python version")
    scan.python = found[1]
    minor = scan.python.rsplit(".", 1)[0]
    folder = "Lib/site-packages" if os.name == "nt" else f"lib/python{minor}/site-packages"
    site = local(root, f".venv/{folder}")
    budget = 32_000_000
    for index, item in enumerate(site.iterdir()):
        if index >= 8000:
            raise ValueError("environment entry limit exceeded")
        if not item.name.endswith(".dist-info"):
            continue
        data = read(root, (item / "METADATA").relative_to(root), min(budget, 2_000_000))
        budget -= len(data.encode())
        if budget < 0:
            raise ValueError("metadata budget exceeded")
        meta = Parser().parsestr(data, headersonly=True)
        name = canonicalize_name(meta["Name"] or "", validate=True)
        if name in scan.installed:
            scan.gaps.append(f"ambiguous installed metadata for {name}")
        scan.installed[name] = (Version(meta["Version"] or ""), meta)
    return dict(
        default_environment(),
        python_version=minor,
        python_full_version=scan.python,
        implementation_version=scan.python,
    )


def declarations(root, scan, dev):
    dependencies = []
    if local(root, "pyproject.toml").exists():
        config = tomllib.loads(read(root, "pyproject.toml"))
        project = config.get("project", {})
        scan.check_python("project", project.get("requires-python"))
        if "dependencies" in project.get("dynamic", []) or "poetry" in config.get("tool", {}):
            scan.gaps.append("dynamic or Poetry declarations need manual verification")
        groups = [project.get("dependencies", [])]
        if dev:
            groups.append(config.get("dependency-groups", {}).get("dev", []))
        for group in groups:
            if not isinstance(group, list):
                raise ValueError("invalid dependency group")
            dependencies.extend(group)
        if "dependencies" not in project and not dependencies:
            scan.gaps.append("no static project dependency list")
    for file in ["requirements.txt", "requirements-dev.txt"] if dev else ["requirements.txt"]:
        if local(root, file).exists():
            for line in read(root, file).splitlines():
                text = re.split(r"\s+#", line.strip(), maxsplit=1)[0]
                if text and not text.startswith("#"):
                    dependencies.append(text)
    if not dependencies and not local(root, "pyproject.toml").exists():
        scan.gaps.append("no Python dependency declarations found")
    return dependencies


def scan_repo(root, dev=False):
    result = Scan()
    if not local(root, ".venv/pyvenv.cfg").is_file():
        result.gaps.append("no .venv detected; create the project environment first")
        return result
    env = environment(root, result)
    queue = deque(("project", spec, "") for spec in declarations(root, result, dev))
    expanded = set()
    for _ in range(4096):
        if not queue:
            break
        parent, raw, extra = queue.popleft()
        try:
            if not isinstance(raw, str) or len(raw) > 1024:
                raise ValueError
            req = Requirement(raw)
            if req.marker and not req.marker.evaluate(dict(env, extra=extra)):
                continue
        except (ValueError, KeyError, TypeError):
            result.gaps.append(f"{parent} has an unsupported requirement or marker")
            continue
        name = canonicalize_name(req.name)
        result.checked.add(name)
        if req.url:
            result.gaps.append(f"{name} source URL cannot be verified offline")
        if name not in result.installed:
            result.issues.append(f"{parent} needs {name}{req.specifier}, missing")
            continue
        version, meta = result.installed[name]
        if req.specifier and not req.specifier.contains(version, prereleases=True):
            result.issues.append(f"{parent} needs {name}{req.specifier}, found {version}")
        if (name, "") not in expanded:
            result.check_python(name, meta.get("Requires-Python"))
        for feature in ["", *sorted(req.extras)]:
            if (name, feature) in expanded:
                continue
            expanded.add((name, feature))
            if feature and canonicalize_name(feature) not in {
                canonicalize_name(x) for x in meta.get_all("Provides-Extra", [])
            }:
                result.gaps.append(f"{name} does not advertise extra {feature}")
            children = meta.get_all("Requires-Dist", [])
            if len(children) + len(queue) > 4096:
                raise ValueError("dependency graph limit exceeded")
            queue.extend((name, child, feature) for child in children)
    if queue:
        result.gaps.append("dependency graph limit reached")
    result.issues = sorted(set(result.issues))
    result.gaps = sorted(set(result.gaps))
    return result
