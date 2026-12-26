"""Bounded Python file-open observations for trusted test processes."""

import hashlib
import os
import re

from .core import digest

# Running source directly keeps the portable edition independent of installed packages.
# The parent matches path digests against Git inventories. No child-supplied path is opened.
BOOTSTRAP = r"""
import atexit, hashlib, os, runpy, sys

output, runner = sys.argv[1:3]
sys.argv = sys.argv[2:]
root = os.path.normcase(os.getcwd()).rstrip(os.sep) + os.sep
opened = set()
owner = os.getpid()
children = False
active = False
complete = True

def observe(event, args):
    global active, complete, children
    if event in ("subprocess.Popen", "os.system", "os.exec", "os.spawn", "os.posix_spawn", "os.fork", "os.forkpty"):
        children = True
    if event == "somna.ready":
        active = True
    if event != "open" or not complete:
        return
    try:
        name, mode, flags = args
        if isinstance(name, int) or flags & os.O_WRONLY:
            return
        path = os.path.normcase(os.path.abspath(os.fsdecode(name)))
        if path.startswith(root):
            rel = path[len(root):].replace(os.sep, "/")
            opened.add(hashlib.sha256(os.fsencode(rel)).hexdigest())
            if len(opened) > 32768:
                complete = False
    except Exception:
        complete = False

def finish():
    if os.getpid() == owner and active and complete:
        header = "WORKSPACE" if children else "OPEN"
        payload = ("SOMNA-READS-2\n" + header + "\n" + "".join(p+"\n" for p in sorted(opened)) + "END\n").encode()
        with open(output, "xb") as stream:
            stream.write(payload)

sys.addaudithook(observe)
sys.audit("somna.ready")
atexit.register(finish)
runpy.run_module(runner, run_name="__main__", alter_sys=True)
"""


def instrument(command, output):
    python, flag, module, runner, *args = command
    if flag != "-B" or module != "-m" or runner not in ("unittest", "pytest"):
        raise ValueError("expected a Python test runner")
    return [python, flag, "-c", BOOTSTRAP, str(output), runner, *args]


def decode(output):
    limit = 32768 * 65 + 28
    with output.open("rb") as f:
        raw = f.read(limit + 1)
    if len(raw) > limit or not raw.startswith(b"SOMNA-READS-2\n") or not raw.endswith(b"END\n"):
        raise ValueError("incomplete read observation")
    scope, *values = raw.split(b"\n")[1:-2]
    if scope not in (b"OPEN", b"WORKSPACE") or len(values) > 32768:
        raise ValueError("invalid observation scope")
    if any(not re.fullmatch(b"[a-f0-9]{64}", v) for v in values):
        raise ValueError("invalid read observation")
    return {v.decode("ascii") for v in values}, scope == b"WORKSPACE"


def match(observed, before, after):
    """Keep only visible files with stable, supported snapshots at both boundaries."""
    result = set()
    for path in before.keys() | after.keys():
        key = os.path.normcase(path).replace(os.sep, "/")
        if hashlib.sha256(os.fsencode(key)).hexdigest() not in observed:
            continue
        if before.get(path) != after.get(path) or after[path][0] == "unsupported":
            raise ValueError("observed input changed or unsupported")
        result.add(path)
    return result


def fingerprint(base, learned, files, wide):
    return digest(["reads/2", wide, base, {p: files.get(p) for p in learned}])
