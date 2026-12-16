"""Post-study check of the constant labels via Git's revision:path syntax."""

import io
import json
import re
import sys
import tomllib
from pathlib import Path

from somna.sources import git

TARGETS = {
    "pipx": ("src/pipx/__main__.py", "pipx.__main__:cli", rb"^from pipx\.main import cli\s*$"),
    "black": ("src/black/__init__.py", "black:patched_main", rb"^def patched_main\("),
}


def check(name, repo):
    plan = json.loads(Path(__file__).with_name("plan.json").read_text())
    ids = plan["sources"][name]["commits"]
    module, binding, pattern = TARGETS[name]
    # Fixed paths from the observed declarations, independent of the tree walker.
    queries = [f"{sha}:{path}\n" for sha in ids for path in ("pyproject.toml", module)]
    stream = io.BytesIO(git(repo, "cat-file", "--batch", data="".join(queries).encode()))

    def read():
        oid, kind, size = stream.readline().split()
        raw = stream.read(int(size))
        if kind != b"blob" or len(raw) != int(size) or stream.read(1) != b"\n":
            raise ValueError("unexpected response")
        return oid, raw

    manifests, modules = set(), set()
    for sha in ids:
        manifest_id, meta = read()
        module_id, raw = read()
        manifests.add(manifest_id)
        modules.add(module_id)
        actual = tomllib.loads(meta.decode())["project"]["scripts"][name]
        if actual != binding or not re.search(pattern, raw, re.M):
            raise ValueError(f"unexpected declaration at {sha}")
        if name == "pipx" and re.search(rb"^(async +)?def +cli *\(", raw, re.M):
            raise ValueError(f"also defines cli at {sha}")
    print(name, len(ids), "matched", len(manifests), "manifests", len(modules), "modules")


if __name__ == "__main__":
    check(sys.argv[1], Path(sys.argv[2]))
