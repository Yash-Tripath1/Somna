"""Opt-in native reader. Only a complete, validated response can become evidence."""

import hashlib
import io
import os
import subprocess
from pathlib import Path

from .workspace import LIMIT, MAX_BYTES

MAGIC = b"SOMNA1\0"
MAX_REQUEST = 8 << 20


def executable(path):
    path = Path(path)
    if not path.is_absolute() or not path.is_file():
        raise ValueError("--reader requires an absolute path to a trusted Somna binary")
    if os.name == "nt" and path.suffix.lower() != ".exe":
        raise ValueError("expected a .exe reader on Windows")
    return path


def record(path, op):
    try:
        return op + path.encode("utf8") + b"\0"
    except UnicodeEncodeError as exc:
        raise ValueError("native reader requires UTF-8 paths, omit --reader") from exc


def decode(data, requests, *, python_sources=False):
    stream = io.BytesIO(data)
    files, payloads = {}, {}
    remaining = MAX_BYTES
    if stream.read(len(MAGIC)) != MAGIC:
        raise ValueError("incompatible native reader")
    for path, op in requests:
        expected = record(path, op)
        if stream.read(len(expected)) != expected:
            raise ValueError("native path or operation mismatch")
        tag = stream.read(1)
        if tag == b"\x02":
            continue
        if op == b"?" and tag == b"\x04":
            files[path] = None
        elif op != b"?" and tag == b"\x03":
            files[path] = ["unsupported", None, -1]
        elif op != b"?" and tag in (b"\x00", b"\x01"):
            length = stream.read(8)
            size = int.from_bytes(length, "little")
            if len(length) != 8 or size > remaining or (op == b"s" and size > LIMIT):
                raise ValueError("invalid native payload length")
            remaining -= size
            raw = stream.read(size)
            if len(raw) != size:
                raise ValueError("truncated native payload")
            mode = "100755" if tag == b"\x01" else "100644"
            files[path] = [mode, hashlib.sha256(raw).hexdigest(), size]
            if op == b"s" or (python_sources and path.endswith(".py") and size <= LIMIT):
                payloads[path] = raw
        else:
            raise ValueError("unexpected native frame")
    if stream.read(1):
        raise ValueError("unexpected trailing native data")
    return files, payloads


def collect(repo, reader, requests, *, python_sources=False):
    binary = executable(reader)
    payload = bytearray(MAGIC)
    for path, op in requests:
        payload.extend(record(path, op))
        if len(payload) > MAX_REQUEST:
            raise ValueError("native path request exceeds 8 MiB")
    try:
        proc = subprocess.run(
            [str(binary)], cwd=repo, input=bytes(payload), capture_output=True, timeout=30
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("native reader timed out after 30 seconds") from exc
    if proc.returncode:
        detail = proc.stderr[:400].decode("utf8", "replace").strip()
        raise ValueError(f"native read failed ({proc.returncode}): {detail}")
    return decode(proc.stdout, requests, python_sources=python_sources)
