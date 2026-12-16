"""Offline, bounded Git plumbing. One fresh process and no shared blob cache per arm."""

import os
import re
import subprocess
from contextlib import contextmanager

from .core import Event
from .sources import git
from .study import require


def discover(repo, spec):
    require(
        git(repo, "rev-parse", "--is-shallow-repository").strip() == b"false", "need full history"
    )
    require(
        git(repo, "rev-parse", "--show-object-format").strip() == b"sha1",
        "requires SHA-1 repository",
    )
    ids = spec["commits"]
    require(
        ids and all(re.fullmatch("[a-f0-9]{40}", x) for x in ids) and ids[-1] == spec["head"],
        "invalid manifest",
    )
    raw = git(
        repo,
        "log",
        "--no-show-signature",
        "--format=%H %T %ct %P",
        "--first-parent",
        "-n",
        str(len(ids)),
        ids[-1],
        "--",
    )
    rows = raw.decode().splitlines()[::-1]
    events = []
    for i, (line, sha) in enumerate(zip(rows, ids, strict=True)):
        actual, tree, stamp, *parents = line.split()
        parent = parents[0] if parents else None
        require(
            sha == actual and parent == (ids[i - 1] if i else spec["base"]), "first-parent mismatch"
        )
        events.append((Event("entry", i + 1, sha, parent, int(stamp), len(parents), (), ()), tree))
    return events


class Unsupported(ValueError):
    """An incomplete observation must never create reusable evidence."""


@contextmanager
def reader(repo):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_TERMINAL_PROMPT="0",
        GIT_NO_LAZY_FETCH="1",
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_ALLOW_PROTOCOL="",
    )
    args = [
        "git",
        "-C",
        str(repo),
        "-c",
        "core.hooksPath=" + os.devnull,
        "-c",
        "core.fsmonitor=false",
        "cat-file",
        "--batch-command",
    ]
    with subprocess.Popen(args, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:

        def read(oid, kind, limit):
            def request(cmd):
                proc.stdin.write(f"{cmd} {oid}\n".encode())
                proc.stdin.flush()
                parts = proc.stdout.readline(160).split()
                require(
                    len(parts) == 3 and parts[:2] == [oid.encode(), kind.encode()],
                    "missing or wrong Git object",
                )
                return int(parts[2])

            size = request("info")
            if size > limit:
                raise Unsupported("oversize " + kind)
            require(request("contents") == size, "Git size mismatch")
            body = proc.stdout.read(size)
            require(len(body) == size and proc.stdout.read(1) == b"\n", "truncated object")
            return body

        try:
            yield read
        finally:
            proc.stdin.close()
            if proc.wait(timeout=10):
                raise ValueError("git cat-file failed")


class Snapshot:
    def __init__(self, read, root, plan):
        self.read = read
        self.root = root
        self.plan = plan
        self.trees = {}

    def entries(self, oid):
        if oid not in self.trees:
            raw = self.read(oid, "tree", self.plan["max_tree_bytes"])
            entries = {}
            pos = 0
            while pos < len(raw):
                stop = raw.index(b"\0", pos)
                mode, name = raw[pos:stop].split(b" ", 1)
                entries[name.decode("utf8", "surrogateescape")] = (
                    mode.decode(),
                    raw[stop + 1 : stop + 21].hex(),
                )
                pos = stop + 21
            self.trees[oid] = entries
        return self.trees[oid]

    def file(self, path):
        mode, oid = self.locate(path)
        if oid is None:
            return None, None
        return mode, self.read(oid, "blob", self.plan["max_blob_bytes"])

    def locate(self, path):
        """Resolve a regular file without fetching its payload."""
        current = self.root
        parts = path.split("/")
        for i, part in enumerate(parts):
            entry = self.entries(current).get(part)
            if entry is None:
                return None, None
            mode, current = entry
            if i == len(parts) - 1:
                if mode not in ("100644", "100755"):
                    raise Unsupported("non-regular input")
                return mode, current
            if mode != "40000":
                raise Unsupported("unsupported directory")
