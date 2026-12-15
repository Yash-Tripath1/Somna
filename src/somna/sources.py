"""Read committed objects, ignoring worktree contents and replacement refs."""

import json
import os
import random
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .core import Event


def git(repo, *args, data=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_NO_LAZY_FETCH="1",
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_TERMINAL_PROMPT="0",
        GIT_ALLOW_PROTOCOL="",
    )
    proc = subprocess.run(
        [
            "git",
            "-c",
            "core.hooksPath=" + os.devnull,
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.autocrlf=false",
            "-C",
            str(repo),
            *args,
        ],
        input=data,
        capture_output=True,
        env=env,
        timeout=90,
    )
    if proc.returncode:
        raise ValueError(proc.stderr.decode(errors="replace").strip() or "Git command failed")
    return proc.stdout


@dataclass(frozen=True)
class Trace:
    events: tuple[Event, ...]
    truncated: bool

    def scope(self):
        first, last = self.events[0], self.events[-1]
        return dict(
            trace=first.trace,
            base=first.parent,
            first=first.snapshot,
            head=last.snapshot,
            count=len(self.events),
            root=first.parent is None,
            truncated=self.truncated,
            merges=sum(e.parents > 1 for e in self.events),
        )


def history(repo: Path, name="local", limit=100):
    if limit < 1:
        raise ValueError("limit must be positive")
    if git(repo, "rev-parse", "--is-shallow-repository").strip() == b"true":
        raise ValueError("Shallow history has an ambiguous boundary. Use a full clone.")
    head = git(repo, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    lines = (
        git(
            repo,
            "log",
            "--no-show-signature",
            "--first-parent",
            "--format=%H %ct %P",
            "-n",
            str(limit + 1),
            head,
            "--",
        )
        .decode()
        .splitlines()
    )
    events = []
    for i, line in enumerate(reversed(lines[:limit]), 1):
        sha, when, *parents = line.split()
        pair = [parents[0], sha] if parents else ["--root", sha]
        raw = git(
            repo,
            "diff-tree",
            "--no-commit-id",
            "--no-ext-diff",
            "--no-textconv",
            "-r",
            "-z",
            "-M",
            "--name-status",
            *pair,
            "--",
        )
        fields = iter(raw.split(b"\0")[:-1])
        paths = []
        changes = []
        for field in fields:
            status = field.decode()
            changes.append(status)
            for _ in range(2 if status[0] in "RC" else 1):
                paths.append(next(fields).decode("utf8", "surrogateescape"))
        events.append(
            Event(
                name,
                i,
                sha,
                parents[0] if parents else None,
                int(when),
                len(parents),
                tuple(paths),
                tuple(changes),
            )
        )
    return Trace(tuple(events), len(lines) > limit)


def read_inputs(repo, snapshot):
    """Only regular UTF-8 blobs in the contract namespace, with explicit read limits."""
    entries = git(repo, "ls-tree", "-rlz", snapshot, "--", "README.md", "modules").split(b"\0")
    files = {}
    pending = {}
    total = 0
    for entry in entries:
        if not entry:
            continue
        metadata, path = entry.split(b"\t", 1)
        path = path.decode("utf8", "surrogateescape")
        if path != "README.md" and not path.endswith(".json"):
            continue
        mode, _, oid, size = metadata.split()
        files[path] = None
        if mode in (b"100644", b"100755") and int(size) <= 262144:
            total += int(size)
            if total > 4194304 or len(pending) >= 4096:
                # Keep metadata replay available even if the contract cannot be read.
                return {"README.md": None}
            pending[path] = (oid, int(size))
    if pending:
        raw = git(
            repo, "cat-file", "--batch", data=b"".join(oid + b"\n" for oid, _ in pending.values())
        )
        start = 0
        for path, (oid, size) in pending.items():
            end = raw.index(b"\n", start)
            if raw[start:end].split() != [oid, b"blob", str(size).encode()]:
                raise ValueError("Unexpected Git object")
            blob = raw[end + 1 : end + 1 + size]
            start = end + size + 2
            if b"\0" not in blob:
                try:
                    files[path] = blob.decode()
                except UnicodeDecodeError:
                    pass
    return files


def generate(repo: Path, seed: int, commits: int, modules: int):
    """Import one deterministic stream into a fresh, local repository."""
    repo.mkdir(parents=True, exist_ok=False)
    git(repo, "init", "-q", "--template=", "--object-format=sha1", "-b", "main")
    structure = random.Random(f"structure:{seed}")
    edits = random.Random(f"edits:{seed}")
    names = [f"m{i}" for i in range(modules)]
    structure.shuffle(names)
    active, alternate = names[:2]
    root = {"requires": [active], "exports": []}
    spec = {name: {"requires": [], "exports": ["file", "verbose"]} for name in names}

    def module(name):
        return f"modules/{name}.json"

    files = {module(k): json.dumps(v) for k, v in {**spec, "cli": root}.items()}
    command = "somna-example: cli --file\n"
    files["README.md"] = command
    files["notes.txt"] = "notes\n"
    stream = bytearray()
    for i in range(commits):
        before = files.copy() if i else {}
        if i:
            # Vary dwell times, include harmless edits and exact content reversions.
            pick = edits.random()
            if pick < 0.29:
                files["notes.txt"] = f"revision {i}\n"
            elif pick < 0.47:
                name = edits.choice(names)
                spec[name]["exports"] = (
                    ["file", "verbose"] if "file" not in spec[name]["exports"] else ["verbose"]
                )
                files[module(name)] = json.dumps(spec[name])
            elif pick < 0.60:
                active, alternate = alternate, active
                root["requires"] = [active]
                files[module("cli")] = json.dumps(root)
            elif pick < 0.76:
                spec[active]["exports"] = ["file"] if "file" not in spec[active]["exports"] else []
                files[module(active)] = json.dumps(spec[active])
            elif pick < 0.88:
                files["README.md"] = (
                    command if files["README.md"] != command else command.replace("file", "verbose")
                )
            else:
                path = module(active)
                files[path] = json.dumps(
                    spec[active], indent=2 if "\n" not in files[path] else None
                )
        msg = f"Revision {i + 1}"
        stream.extend(
            (
                f"commit refs/heads/main\ncommitter Fixture <fixture@example.invalid> {1609459200 + 60 * i} +0000\n"
                f"data {len(msg)}\n{msg}\n"
            ).encode()
        )
        for path, value in sorted(files.items()):
            if before.get(path) != value:
                stream.extend(
                    f"M 100644 inline {path}\ndata {len(value.encode())}\n{value}\n".encode()
                )
        stream.extend(b"\n")
    git(repo, "fast-import", "--quiet", data=bytes(stream))
    git(repo, "read-tree", "HEAD")
    for path, value in files.items():
        dest = repo / path
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(value.encode())
