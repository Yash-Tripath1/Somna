"""One-shot repository bot. Runs a user command only after an explicit --."""

import argparse
import hashlib
import re
import shlex
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from packaging.utils import canonicalize_name

from .dependencies import local, read, scan_repo
from .models import local as model

HOOKS = ("post-merge", "post-checkout", "post-commit")


def configure(cmd):
    mode = cmd.add_mutually_exclusive_group()
    mode.add_argument("--install", action="store_true", help="enable advisory local Git hooks")
    mode.add_argument("--remove", action="store_true", help="remove this installation's hooks")
    mode.add_argument("--log", help="also inspect a failure log relative to this checkout")
    cmd.add_argument(
        "--dev", action="store_true", help="include dev group and requirements-dev.txt"
    )
    inference = cmd.add_mutually_exclusive_group()
    inference.add_argument("--model", help="optional llama.cpp alias for ambiguous test failures")
    inference.add_argument(
        "--local", action="store_true", help="use on-demand Qwen for ambiguous module API failures"
    )
    cmd.add_argument("--port", type=int, default=8080)
    cmd.add_argument("run", nargs=argparse.REMAINDER, help="-- COMMAND [ARGS...] to monitor")


def hooks(root, remove, dev, archive=None):
    git = local(root, ".git")
    if not git.is_dir():
        raise ValueError("run from a regular Git checkout root")
    configured = subprocess.run(
        ["git", "config", "--get", "core.hooksPath"],
        cwd=root,
        capture_output=True,
        timeout=5,
        check=False,
    )
    if configured.returncode != 1:
        raise ValueError("cannot manage hooks with custom or unreadable Git configuration")
    python = Path(sys.executable).absolute()
    if python.is_relative_to(root) or Path(__file__).resolve().is_relative_to(root):
        raise ValueError("install Somna outside the target repo, e.g. with uv tool install")
    command = shlex.quote(python.as_posix()) + " -I "
    command += "-S " + shlex.quote(archive.as_posix()) if archive else "-m somna bot"
    script = (
        f"#!/bin/sh\n# Somna advisory hook\n{command}" + (" --dev" if dev else "") + "\nexit 0\n"
    )
    folder = local(root, ".git/hooks")
    paths = [local(root, f".git/hooks/{name}") for name in HOOKS]
    for path in paths:
        if path.exists() and read(root, path.relative_to(root), 4096) != script:
            raise ValueError(
                f"leaving existing {path.name} untouched; check --dev and installation"
            )
    if not remove:
        folder.mkdir(exist_ok=True)
    for path in paths:
        if remove:
            path.unlink(missing_ok=True)
        elif not path.exists():
            with path.open("x", encoding="utf8", newline="\n") as f:
                f.write(script)
            path.chmod(0o755)
    print("Somna Git hooks", "removed." if remove else "enabled for checkout, merge and commit.")


def import_check(root, scan, name, previous):
    """An old hit can change probe order. It cannot supply today's observation."""
    site = "Lib" if sys.platform == "win32" else f"lib/python{scan.python.rsplit('.', 1)[0]}"
    probes = {"environment": [f".venv/{site}/site-packages"], "source": [".", "src"]}
    order = ["source", "environment"] if previous == "source" else ["environment", "source"]
    if previous:
        print("Prior import evidence:", previous)
    for probe in order:
        print("Inspecting", probe)
        for folder in probes[probe]:
            candidate = local(root, f"{folder}/{name}")
            if local(root, f"{folder}/{name}.py").is_file() or candidate.is_dir():
                if previous and previous != probe:
                    print("Current evidence differs from the earlier location. Recheck the theory.")
                print(
                    "Found a candidate in",
                    probe + ". Check interpreter, search path and shadowing.",
                )
                return probe
    if previous in probes:
        print("Contradiction: the earlier module candidate is no longer visible.")
    package = canonicalize_name(name)
    if package in scan.checked and package not in scan.installed:
        print("Same-name dependency missing. Check environment sync and verify the import mapping.")
    else:
        print("Unresolved. Check package mapping, compiled modules and the failing interpreter.")
    return "unresolved"


def investigate(root, scan, args, *, database=None, reverse=False, log=None):
    if log is None:
        log = read(root, args.log, 1_048_576)
    failure = re.search(
        r"""ModuleNotFoundError: No module named ['"]([A-Za-z_]\w{0,100})(?:\.[\w.]+)?['"]""",
        log,
        re.ASCII,
    )
    if failure:
        if not scan.python:
            print("Unresolved import failure. No local environment to inspect.")
            return
        name = failure[1]
        key = hashlib.sha256(f"{root}\0{name}".encode()).hexdigest()
        path = database or Path.home() / ".somna" / "imports.sqlite3"
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS observations (id INTEGER PRIMARY KEY, scope TEXT, location TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP)"
            )
            db.execute("CREATE INDEX IF NOT EXISTS imports_by_scope ON observations(scope,id)")
            recent = db.execute(
                "SELECT location FROM observations WHERE scope=? ORDER BY id DESC LIMIT 4", (key,)
            ).fetchall()
            prior = next((row[0] for row in recent if row[0] in ("source", "environment")), "")
            location = import_check(root, scan, name, prior)
            if not recent or recent[0][0] != location:
                db.execute("INSERT INTO observations(scope,location) VALUES (?,?)", (key, location))
        return
    from .api_probe import probe

    finding = probe(root, scan, log, enabled=args.local, database=database, reverse=reverse)
    if finding is not None:
        return finding
    labels = tuple(model.signals(log))
    if not labels:
        print("Unresolved. No supported Python failure in the log.")
        return
    focus = labels[0]
    if args.model and len(labels) > 1:
        runner = "unittest" if "unittest" in log else "pytest"
        advice = model.suggest(args.model, args.port, model.Evidence(runner, labels, False, False))
        if "focus" in advice:
            focus = advice["focus"]
            print("Local model suggested:", focus)
        else:
            print("Local model unavailable or invalid. Using rules.")
    print("Suggested check:", model.ACTIONS[focus])


def execute(args, archive=None):
    root = Path.cwd()
    if args.run:
        if args.run[0] != "--" or len(args.run) < 2 or args.install or args.remove or args.log:
            raise ValueError("use bot [options] -- COMMAND [ARGS...] without hook or log options")
        from .intercept import run

        return run(root, args)
    if args.local and not args.log:
        raise ValueError("--local requires --log")
    if args.model and not args.log:
        raise ValueError("--model requires --log")
    if args.install or args.remove:
        hooks(root, args.remove, args.dev, archive)
        return 0
    try:
        scan = scan_repo(root, args.dev)
        print(
            f"Somna | .venv Python {scan.python or 'unknown'} | {len(scan.checked)} dependencies checked"
        )
        for issue in scan.issues[:30]:
            print("Problem:", issue)
        for gap in scan.gaps[:10]:
            print("Incomplete:", gap)
        if scan.issues:
            print("Check the project manifest and sync the intended environment before retrying.")
        elif not scan.gaps:
            print("Declared dependency checks passed.")
        if args.log:
            investigate(root, scan, args)
        return 1 if scan.issues else 2 if scan.gaps else 0
    except (
        OSError,
        ValueError,
        TypeError,
        AttributeError,
        KeyError,
        RecursionError,
        sqlite3.Error,
    ):
        print(
            "Incomplete: check the environment, manifests and input paths. Use regular local files."
        )
        return 2
