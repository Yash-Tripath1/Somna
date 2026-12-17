"""Persistent, per-repository scans of committed Git trees."""

import io
import json
import os
import platform
import re
import tempfile
import time
from collections import Counter
from pathlib import Path, PurePosixPath

from . import workspace
from .checks import KINDS, parse
from .core import canonical, digest
from .sources import git

VERSION = "check/2"
LIMIT = 1 << 20
MAX_STATE = 32 << 20


def require(condition, message):
    if not condition:
        raise ValueError(message)


def difference(items, previous):
    """Match duplicate links by file and destination, ignoring line shifts."""

    def key(item):
        path, line, code, detail = item
        return (path, None if code == "missing-link" else line, code, detail)

    available = Counter(map(key, previous))
    result = []
    for item in items:
        if available[key(item)]:
            available[key(item)] -= 1
        else:
            result.append(tuple(item))
    return sorted(result)


def resolve(repo, rev):
    require(rev == "HEAD" or re.fullmatch("[0-9a-f]{40}", rev), "use HEAD or a full SHA-1 commit")
    commit = git(repo, "rev-parse", "--verify", rev + "^{commit}").decode().strip()
    require(re.fullmatch("[0-9a-f]{40}", commit) and rev in ("HEAD", commit), "need SHA-1 commit")
    return commit


def inventory(repo, commit):
    data = git(repo, "ls-tree", "--full-tree", "-rlz", commit)
    files = {}
    for line in data.split(b"\0"):
        if line:
            meta, raw = line.split(b"\t", 1)
            mode, _, oid, size = meta.decode().split()
            path = raw.decode("utf8", "surrogateescape")
            files[path] = [mode, oid, int(size) if size.isdigit() else -1]
    return files


def contents(repo, requests):
    """Read bounded batches from the same immutable tree as discovery."""
    if not requests:
        return
    require(
        sum(size for _, _, size in requests) <= 64 * LIMIT, "scan exceeds 64 MiB. Narrow --scope"
    )
    batch = "".join(oid + "\n" for _, oid, _ in requests)
    stream = io.BytesIO(git(repo, "cat-file", "--batch", data=batch.encode()))
    for path, oid, size in requests:
        require(stream.readline() == f"{oid} blob {size}\n".encode(), "unexpected Git object")
        raw = stream.read(size)
        require(len(raw) == size and stream.read(1) == b"\n", "truncated Git object")
        yield path, raw


def load(path):
    if not path.exists():
        return None
    try:
        with path.open("rb") as f:
            raw = f.read(MAX_STATE + 1)
        require(len(raw) <= MAX_STATE, "oversize state")
        record = json.loads(raw)
        body = record["body"]
        require(digest(body) == record["sha256"] and isinstance(body, dict), "invalid checksum")
        return body
    except (KeyError, ValueError, TypeError, RecursionError) as exc:
        raise ValueError("unreadable Somna state. Use --full to rebuild it") from exc


def persist(path, body):
    data = canonical({"body": body, "sha256": digest(body)}).encode()
    require(len(data) <= MAX_STATE, "state too large. Narrow --scope")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
        except BaseException:
            stream.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        # Windows may briefly deny replacement while another process has the state open.
        for attempt in range(7):
            try:
                os.replace(temp, path)
                break
            except PermissionError as exc:
                if getattr(exc, "winerror", None) not in (5, 32, 33) or attempt == 6:
                    raise
                time.sleep(0.005 * 2**attempt)
    finally:
        temp.unlink(missing_ok=True)


def selection(scopes):
    selected = set()
    for item in scopes:
        item = item.rstrip("/") if item != "/" else item
        require(
            item
            and not item.startswith("/")
            and "\\" not in item
            and all(p not in ("", ".", "..") for p in item.split("/")),
            "scope must be a literal repository-relative file or directory",
        )
        selected.add(item)
    return sorted(selected)


def cache_root(state_dir):
    if state_dir is None:
        return Path(os.getenv("LOCALAPPDATA") or Path.home() / ".cache") / "somna"
    return Path(state_dir)


def scan(
    repo,
    rev="HEAD",
    scopes=(),
    state_dir=None,
    full=False,
    *,
    worktree=False,
    reader=None,
    observed=None,
):
    require(worktree or reader is None, "--reader requires --worktree for scanning")
    require(not worktree or rev == "HEAD", "working files cannot be combined with a revision")
    scopes = selection(scopes)
    if worktree:
        if observed is None:
            repo, commit, names = workspace.discover(repo)
            files, payloads = workspace.snapshot(repo, scopes, KINDS, reader=reader, names=names)
        else:
            repo, commit, files, payloads = observed
    else:
        repo = Path(repo).resolve()
        commit = resolve(repo, rev)
    identity = [str(repo), scopes] + (["worktree"] if worktree else [])
    state_path = cache_root(state_dir) / (digest(identity) + ".json")
    try:
        old = load(state_path)
    except ValueError:
        if not full:
            raise
        old = None
    engine = [VERSION, platform.python_implementation(), platform.python_version()]
    if worktree:
        engine.append("working-inputs/2")
    if old and (old.get("engine") != engine or old.get("identity") != identity):
        old = None
    previous = old["entries"] if old else {}
    if not worktree:
        files = inventory(repo, commit)
    entries, requests = {}, []
    reused, parsed, changed = [], [], []
    for path, meta in files.items():
        kind = KINDS.get(PurePosixPath(path).suffix.lower())
        if not kind or not workspace.included(path, scopes):
            continue
        prior = previous.get(path)
        if not prior or prior["meta"] != meta:
            changed.append(path)
        elif not full and not any(i[0] == "unsupported" for i in prior["issues"]):
            reused.append(path)
            entries[path] = prior
            continue
        entry = entries[path] = {"meta": meta, "kind": kind}
        mode, oid, size = meta
        if mode not in ("100644", "100755") or not 0 <= size <= LIMIT:
            entry.update(parse(path, kind, None))
        else:
            requests.append((path, oid, size))
    incoming = ((p, payloads[p]) for p, _, _ in requests) if worktree else contents(repo, requests)
    for path, raw in incoming:
        entries[path].update(parse(path, entries[path]["kind"], raw))
        parsed.append(path)
    # A target can disappear without changing the linking document.
    present = set(files)
    present.add(".")
    for path in files:
        while "/" in path:
            path = path.rsplit("/", 1)[0]
            if path in present:
                break
            present.add(path)
    problems = []
    labels = Counter(label for entry in entries.values() for label in entry["labels"])
    link_count = 0
    label_count = 0
    for path, entry in sorted(entries.items()):
        for code, line, detail in entry["issues"]:
            problems.append([path, line, code, detail])
        for line, target, original in entry["links"]:
            link_count += 1
            if target not in present:
                if labels[original] == 1:
                    label_count += 1
                else:
                    problems.append([path, line, "missing-link", target])
    if not entries:
        problems.append([".", 0, "empty", "no supported files selected"])
    else:
        for scope in scopes:
            if not any(p == scope or p.startswith(scope + "/") for p in entries):
                problems.append([scope, 0, "empty", "no supported files in this scope"])
    prior_problems = old["problems"] if old else []
    body = dict(commit=commit, identity=identity, engine=engine, entries=entries, problems=problems)
    if body != old or full:
        persist(state_path, body)
    return dict(
        commit=commit,
        worktree=worktree,
        reader=("native" if reader else "python") if worktree else "git",
        baseline=old["commit"] if old else None,
        engine=engine,
        scopes=scopes,
        files=len(entries),
        links=link_count,
        label_matches=label_count,
        parsed=parsed,
        reused=reused,
        changed=changed,
        removed=sorted(previous.keys() - entries.keys()),
        issues=problems,
        added=difference(problems, prior_problems),
        cleared=difference(prior_problems, problems),
        evidence=digest([entries, problems]),
        state=str(state_path),
    )
