"""Snapshot visible working files without following symlinks or Git filters."""

import hashlib
import os
import stat
from pathlib import Path, PurePosixPath

from .sources import git

LIMIT = 1 << 20
MAX_BYTES = 64 * LIMIT


def root(repo):
    path = git(repo, "rev-parse", "--show-toplevel").rstrip(b"\r\n")
    if not path:
        raise ValueError("need a working tree")
    return Path(os.fsdecode(path)).resolve()


def discover(repo):
    """One root, HEAD and visible path list for a single poll."""
    raw = git(repo, "rev-parse", "--show-toplevel", "--verify", "HEAD^{commit}")
    top, _, oid = raw.rstrip(b"\r\n").rpartition(b"\n")
    if not top or len(oid) != 40 or any(c not in b"0123456789abcdef" for c in oid):
        raise ValueError("need a SHA-1 working tree with a commit")
    directory = Path(os.fsdecode(top)).resolve()
    return directory, oid.decode(), visible(directory)


def checkout_identity(repo):
    """Distinguish a reused directory name without keying on every commit or edit."""

    def identity(info):
        if (
            not info.st_ino
            or stat.S_ISLNK(info.st_mode)
            or (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        ):
            raise ValueError("cannot identify working tree for task reuse")
        return info.st_dev, info.st_ino, getattr(info, "st_birthtime_ns", None)

    directory = identity(repo.lstat())
    marker = (repo / ".git").lstat()
    git_id = identity(marker)
    pointer = None
    if stat.S_ISREG(marker.st_mode):
        # Linked worktrees use a pointer file. Never open the path it names.
        pointer = hashlib.sha256(read_file(repo, ".git", marker, 65536)).hexdigest()
    elif not stat.S_ISDIR(marker.st_mode):
        raise ValueError("unsupported .git marker")
    return str(repo), directory, git_id, pointer


def visible(repo):
    return git(repo, "ls-files", "--cached", "--others", "--exclude-standard", "-z")


def included(path, scopes):
    return not scopes or any(path == s or path.startswith(s + "/") for s in scopes)


def inspect_path(repo, path):
    current = repo
    parts = path.split("/")
    for i, part in enumerate(parts):
        if part in ("", ".", "..") or os.name == "nt" and (":" in part or "\\" in part):
            raise ValueError("unsafe Git path")
        current = current / part
        try:
            info = current.lstat()
        except (FileNotFoundError, NotADirectoryError):
            return None
        if (
            stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            return False
        if i < len(parts) - 1 and not stat.S_ISDIR(info.st_mode):
            return False
    return info if stat.S_ISREG(info.st_mode) else False


def file_mode(info):
    # Windows lstat can infer execute bits from a suffix such as .bat.
    # Handle metadata and the Windows Rust reader have no such permission.
    return info.st_mode & ~0o111 if os.name == "nt" else info.st_mode


def read_file(repo, path, info, limit):
    def unchanged(current):
        return (
            current
            and os.path.samestat(info, current)
            and file_mode(current) == file_mode(info)
            and current.st_size == info.st_size
            and current.st_mtime_ns == info.st_mtime_ns
            and current.st_ctime_ns == info.st_ctime_ns
        )

    with (repo / path).open("rb") as stream:
        if not unchanged(os.fstat(stream.fileno())):
            raise ValueError("working file replaced during scan, retry")
        raw = stream.read(min(limit, info.st_size) + 1)
        if (
            len(raw) != info.st_size
            or len(raw) > limit
            or not unchanged(os.fstat(stream.fileno()))
            or not unchanged(inspect_path(repo, path))
        ):
            raise ValueError("working file changed during scan, retry")
    return raw


def requests(names, scopes, kinds, *, python_sources=False, extra=()):
    for name in sorted(set(names.split(b"\0"))):
        if not name or name.endswith(b"/"):
            continue
        path = name.decode("utf8", "surrogateescape")
        if kinds:
            yield (
                path,
                b"s"
                if included(path, scopes) and PurePosixPath(path).suffix.lower() in kinds
                else b"?",
            )
        elif path in extra or included(path, scopes) or (python_sources and path.endswith(".py")):
            yield path, b"r"


def snapshot(
    repo,
    scopes,
    kinds=None,
    *,
    reader=None,
    names=None,
    checked=None,
    python_sources=False,
    extra=(),
):
    """Share hashes only within the same observation. Never use cached stat data across polls."""
    files, payloads = {}, {}
    if names is None:
        names = visible(repo)
    batch = []
    for path, op in requests(names, scopes, kinds, python_sources=python_sources, extra=extra):
        if checked is not None and op == b"r":
            if path not in checked:
                continue
            meta = checked[path]
            # Metadata-only paths and files above the parser cap need the task reader.
            if meta and meta[0] != "unsupported":
                files[path] = meta
                continue
        batch.append((path, op))
    size = sum(meta[2] for meta in files.values())
    if reader is not None:
        from .native import collect

        if batch:
            extra, payloads = collect(repo, reader, batch, python_sources=python_sources)
            if size + sum(v[2] for v in extra.values() if v and v[2] > 0) > MAX_BYTES:
                raise ValueError("working inputs exceed 64 MiB. Narrow the selection")
            files.update(extra)
        return files, payloads
    for path, op in batch:
        info = inspect_path(repo, path)
        if info is None:
            continue
        if op == b"?":
            files[path] = None
            continue
        limit = LIMIT if kinds else MAX_BYTES
        if not info or info.st_size > limit:
            files[path] = ["unsupported", None, -1]
            continue
        size += info.st_size
        if size > MAX_BYTES:
            raise ValueError("working inputs exceed 64 MiB. Narrow the selection")
        raw = read_file(repo, path, info, limit)
        mode = "100755" if file_mode(info) & stat.S_IXUSR else "100644"
        files[path] = [mode, hashlib.sha256(raw).hexdigest(), len(raw)]
        if kinds or (python_sources and path.endswith(".py") and len(raw) <= LIMIT):
            payloads[path] = raw
    return files, payloads
