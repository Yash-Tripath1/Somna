"""Investigate missing module attributes without loading project code."""

import ast
import hashlib
import re
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from packaging.utils import canonicalize_name

from .dependencies import local, read
from .models import offline

ERROR = re.compile(
    r"(?:^|\s)AttributeError: module '([a-zA-Z_]\w{0,100})' has no attribute '([a-zA-Z_]\w{0,100})'",
    re.ASCII,
)
ACTIONS = {
    "workspace": "Check the imported module's __file__ and whether the project file shadows the package.",
    "installed": "Compare the loaded package version and its public API with the caller's requirements.",
}


@dataclass(frozen=True)
class Finding:
    checks: tuple
    suspect: str
    advice: offline.Advice
    prior: str


def inspect(root, file, symbol):
    """Only simple static definitions support a negative observation."""
    try:
        source = read(root, file, 65536)
        if len(re.findall(r"[^\w\s]", source)) > 2000:
            return "unknown"
        body = ast.parse(source).body
    except (SyntaxError, RecursionError, ValueError, OSError, OverflowError):
        return "unknown"
    names = set()
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign) and all(isinstance(t, ast.Name) for t in node.targets):
            names.update(t.id for t in node.targets)
        elif not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)):
            return "unknown"
    if "__getattr__" in names or symbol.startswith("__"):
        return "unknown"
    return "defined" if symbol in names else "no static definition"


def candidates(root, python, module):
    lib = "Lib" if sys.platform == "win32" else f"lib/python{python.rsplit('.', 1)[0]}"
    files = {}
    for kind, folders in (
        ("workspace", (".", "src")),
        ("installed", (f".venv/{lib}/site-packages",)),
    ):
        for folder in folders:
            for suffix in (".py", "/__init__.py"):
                name = f"{folder}/{module}{suffix}"
                if local(root, name).is_file():
                    if kind in files:
                        return {}
                    files[kind] = name
    return files


def stamps(root, files):
    result = {}
    for kind, name in files.items():
        info = local(root, name).stat()
        result[kind] = f"{info.st_mtime_ns}:{info.st_size}"
    return result


def caller_kind(root, log):
    frames = re.findall(r'File "([^"\n]{1,512})", line \d+', log)
    if not frames:
        return "unknown"
    frame = Path(frames[-1])
    if "site-packages" in frame.parts:
        return "third-party"
    return "project" if frame.is_relative_to(root) else "unknown"


def probe(root, scan, log, *, enabled, database=None, reverse=False):
    matches = set(ERROR.findall(log))
    if not matches:
        return None
    if len(matches) != 1 or not scan.python:
        print("Unresolved: need one module failure and an identifiable project environment.")
        return Finding((), "", offline.Advice(), "none")
    module, symbol = matches.pop()
    package = canonicalize_name(module)
    if package in scan.checked and package not in scan.installed:
        print("Inference skipped: verify the missing same-name dependency first.")
        return Finding((), "", offline.Advice(), "none")
    files = candidates(root, scan.python, module)
    if not files:
        print("Unresolved: cannot isolate readable Python candidates. Check the imported path.")
        return Finding((), "", offline.Advice(), "none")
    key = hashlib.sha256(f"{root}\0{scan.python}\0{module}\0{symbol}".encode()).hexdigest()
    path = database or Path.home() / ".somna" / "api.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS probes (
            id INTEGER PRIMARY KEY, scope TEXT, workspace TEXT, installed TEXT,
            suspect TEXT, observed TEXT DEFAULT CURRENT_TIMESTAMP)""")
        db.execute("CREATE INDEX IF NOT EXISTS by_scope ON probes(scope, id)")
        row = db.execute(
            "SELECT workspace,installed,suspect FROM probes WHERE scope=? ORDER BY id DESC LIMIT 1",
            (key,),
        ).fetchone()
        snapshot = stamps(root, files)
        prior = row[2] if row and row[2] in offline.CHOICES else "none"
        change = "unknown"
        if row:
            changed = [k for i, k in enumerate(offline.CHOICES) if row[i] != snapshot.get(k)]
            change = "both" if len(changed) == 2 else changed[0] if changed else "neither"
        print(f"Missing module API | previous suspect: {prior} | changed file metadata: {change}")
        advice = offline.Advice()
        first = prior if prior in files else next(iter(files))
        if enabled and len(files) == 2 and change != "neither":
            print("Ambiguous | starting Qwen locally for one inspection choice...", flush=True)
            advice = offline.choose(prior, change, reverse=reverse, caller=caller_kind(root, log))
            if advice.choice in files:
                first = advice.choice
                print(
                    f"Qwen proposed {first} | {advice.seconds:.2f}s | tokens {advice.prompt_tokens} in, {advice.output_tokens} out"
                )
            else:
                print(f"Model {advice.status}. Falling back to deterministic checks.")
        else:
            print("Model asleep | using deterministic checks.")
        checks = []
        suspect = ""
        for kind in dict.fromkeys((first, *files)):
            outcome = inspect(root, files[kind], symbol)
            checks.append((kind, outcome))
            print(f"Inspect {kind}: {outcome}")
            if outcome == "no static definition":
                suspect = kind
                break
            if kind == advice.choice:
                print("Model lead unconfirmed. Checking the alternative.")
            if kind == prior and outcome == "defined":
                print("Contradiction: the earlier candidate now defines the requested name.")
        if stamps(root, files) != snapshot:
            print("Evidence changed during inspection. Retry before relying on this result.")
            return Finding(tuple(checks), "", advice, prior)
        if suspect:
            print("Next:", ACTIONS[suspect], "Runtime origin unconfirmed.")
        else:
            print("Unresolved: capture the imported module path and interpreter.")
        record = (snapshot.get("workspace"), snapshot.get("installed"), suspect)
        if row != record:
            db.execute(
                "INSERT INTO probes(scope,workspace,installed,suspect) VALUES(?,?,?,?)",
                (key, *record),
            )
        print("Investigation finished. No model process retained.")
        return Finding(tuple(checks), suspect, advice, prior)
