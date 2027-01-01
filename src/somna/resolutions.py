"""Compare a failed run's evidence with the inputs immediately before the next run."""

import hashlib
import json
import re
import shutil
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from .dependencies import local

MODULE = re.compile(r"(?:No module named |module )['\"]([A-Za-z_]\w{0,100})['\"]", re.ASCII)
MANIFESTS = ("pyproject.toml", "requirements.txt", "requirements-dev.txt", "uv.lock")
HINTS = {
    "caller": "Review the failing source and its inputs.",
    "workspace module": "Check the local module and import path.",
    "environment module": "Check the imported package and interpreter.",
    "manifest": "Review dependency declarations and lockfile changes.",
    "environment": "Verify which virtual environment ran.",
}


def digest(*parts):
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def fingerprint(root, name):
    try:
        path = local(root, name)
        if not path.exists():
            return "absent"
        if path.is_file():
            with path.open("rb") as stream:
                data = stream.read(524289)
            if len(data) <= 524288:
                return hashlib.sha256(data).hexdigest()
    except (OSError, ValueError):
        pass
    return "unknown"


def evidence(root, failure, log):
    paths = {file: "manifest" for file in MANIFESTS}
    paths[".venv/pyvenv.cfg"] = "environment"
    if failure.file:
        paths[failure.file] = "caller"
    module = (
        MODULE.search(log) if failure.kind in ("ModuleNotFoundError", "AttributeError") else None
    )
    if module:
        folders = [".", "src"]
        try:
            cfg = local(root, ".venv/pyvenv.cfg")
            if cfg.is_file():
                with cfg.open("rb") as stream:
                    version = re.search(
                        rb"(?m)^version(?:_info)?\s*=\s*(\d+\.\d+)", stream.read(16384)
                    )
                if version:
                    lib = "Lib" if sys.platform == "win32" else "lib/python" + version[1].decode()
                    folders.append(f".venv/{lib}/site-packages")
        except (OSError, ValueError):
            pass
        for folder in folders:
            for suffix in (".py", "/__init__.py"):
                name = (Path(folder) / (module[1] + suffix)).as_posix()
                paths.setdefault(
                    name,
                    "environment module" if folder.startswith(".venv/") else "workspace module",
                )
    return [(name, category, fingerprint(root, name)) for name, category in paths.items()]


def changes(root, snapshot):
    result = set()
    for name, category, old in snapshot:
        new = fingerprint(root, name)
        if category not in HINTS or "unknown" in (old, new) or old == new:
            continue
        change = "appeared" if old == "absent" else "disappeared" if new == "absent" else "changed"
        result.add(f"{category} {change}")
    return sorted(result)


@dataclass(frozen=True)
class Ticket:
    path: Path
    key: str
    generation: int
    previous: str
    changes: list


def begin(root, argv):
    path = Path.home() / ".somna" / "retries.sqlite3"
    key = digest(str(root), argv, shutil.which(argv[0]))
    row = None
    if path.is_file():
        with closing(sqlite3.connect(path, timeout=1)) as db:
            row = db.execute(
                "SELECT generation, symptom, snapshot FROM current WHERE cmd=?", (key,)
            ).fetchone()
    if not row:
        return Ticket(path, key, 0, "", [])
    return Ticket(path, key, row[0], row[1], changes(root, json.loads(row[2])))


def finish(ticket, root, failure=None, log=""):
    if not failure and not ticket.previous:
        return
    snapshot = []
    symptom = ""
    if failure:
        snapshot = evidence(root, failure, log)
        # Hash the terminal error line for specificity. Do not store its contents.
        line = next(
            (
                s.strip()
                for s in reversed(log.splitlines())
                if failure.kind and failure.kind + ":" in s
            ),
            "",
        )
        symptom = digest(failure.kind, failure.file, failure.line, line or log[-512:])
    ticket.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with closing(sqlite3.connect(ticket.path, timeout=1)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS current (
          cmd TEXT PRIMARY KEY, generation INTEGER, symptom TEXT, snapshot TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS recoveries (
          cmd TEXT, symptom TEXT, delta TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP,
          PRIMARY KEY(cmd,symptom))""")
        row = db.execute("SELECT generation FROM current WHERE cmd=?", (ticket.key,)).fetchone()
        if (row[0] if row else 0) != ticket.generation:
            print("Somna: overlapping run. Skipping retry attribution.")
            return
        db.execute(
            "INSERT OR REPLACE INTO current VALUES(?,?,?,?)",
            (ticket.key, ticket.generation + 1, symptom, json.dumps(snapshot)),
        )
        if failure:
            old = db.execute(
                "SELECT delta FROM recoveries WHERE cmd=? AND symptom=?", (ticket.key, symptom)
            ).fetchone()
            if old:
                delta = json.loads(old[0])
                if delta:
                    print(
                        "Prior recovery on this command:",
                        ", ".join(delta) + ". This is a clue only.",
                    )
                    for category, hint in HINTS.items():
                        if any(d.startswith(category + " ") for d in delta):
                            print(hint)
                else:
                    print("Prior pass without a detected change. Check intermittent inputs.")
            if ticket.previous and ticket.previous != symptom:
                print("Failure changed. The previous symptom remains unverified.")
        else:
            db.execute(
                "INSERT OR REPLACE INTO recoveries(cmd,symptom,delta) VALUES(?,?,?)",
                (ticket.key, ticket.previous, json.dumps(ticket.changes)),
            )
            reason = ", ".join(ticket.changes) or "no tracked change detected"
            print(f"Somna | retry passed: {reason}. Cause unconfirmed.")
