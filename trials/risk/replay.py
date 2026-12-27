"""Chronological replay of path-only Markdown checks. Run from the Somna root."""

import argparse
import ast
import json
import subprocess
import warnings
from collections import Counter
from pathlib import Path

from somna import budget, checks

TIPS = {
    "black": "6afc958c2591bde57e9ff1c10896e8e2ff5b0dd1",
    "mkdocs": "2862536793b3c67d9d83c33e0dd6d50a791928f8",
    "pipx": "0f97fb7f36a351e9bd755dc04046b2aacd15e4ff",
    "build": "acd4701f6321b91023ed912f3719124413e0c376",
}


def git(repo, *args, data=None):
    return subprocess.check_output(["git", "-C", repo, *args], input=data)


def changes(repo, tip):
    raw = git(
        repo,
        "log",
        "--reverse",
        "--first-parent",
        "--root",
        "--raw",
        "-z",
        "--no-abbrev",
        "--no-renames",
        "--diff-merges=first-parent",
        "--format=@%H",
        tip,
    )
    parts = iter(raw.split(b"\0"))
    log = []
    for part in parts:
        if not part:
            continue
        if part.startswith(b"@"):
            log.append((part[1:].decode(), []))
        else:
            _, mode, _, oid, _ = part.split()
            path = next(parts).decode("utf8", "surrogateescape")
            log[-1][1].append((path, mode.decode(), oid.decode()))
    if [c for c, _ in log] != git(
        repo, "rev-list", "--reverse", "--first-parent", tip
    ).decode().splitlines():
        raise ValueError("commit history mismatch")
    return log


def verify(repo, commit, tree):
    actual = {}
    for line in git(repo, "ls-tree", "-r", "-z", commit).split(b"\0"):
        if line:
            info, path = line.split(b"\t", 1)
            mode, _, oid = info.decode().split()
            actual[path.decode("utf8", "surrogateescape")] = (mode, oid)
    if tree != actual:
        raise ValueError(f"inventory mismatch at {commit}")


def python_info(raw, project):
    """Approximate absolute from-import availability. Never execute source."""
    imports, names = set(), set()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(raw)
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return None
    for node in ast.walk(tree):
        if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for entry in node.names:
                names.add(entry.asname or entry.name.split(".")[0])
                if (
                    isinstance(node, ast.ImportFrom)
                    and not node.level
                    and node.module
                    and node.module.split(".")[0] == project
                    and entry.name != "*"
                ):
                    imports.add((node.module, entry.name))
    return names, imports


def import_reference(docs):
    modules = {}
    for path, (_, info) in docs.items():
        module = (
            path.removeprefix("src/")
            .removesuffix(".py")
            .removesuffix("/__init__")
            .replace("/", ".")
        )
        modules.setdefault(module, set()).update(info[0] if info else {"*"})

    def missing(pair):
        module, symbol = pair
        names = modules.get(module, ())
        return symbol not in names and "*" not in names and module + "." + symbol not in modules

    return {
        path: (oid, any(map(missing, info[1])))
        for path, (oid, info) in docs.items()
        if info and info[1]
    }


def documents(repo, log, project):
    names = {}
    for _, updates in log:
        for path, mode, oid in updates:
            if mode.startswith("100") and path.lower().endswith(".py" if project else ".md"):
                names.setdefault(oid, set()).add(path)
    parsed = {}
    ids = sorted(names)
    for i in range(0, len(ids), 100):
        batch = ids[i : i + 100]
        data = git(repo, "cat-file", "--batch", data=("\n".join(batch) + "\n").encode())
        cursor = 0
        for oid in batch:
            end = data.index(b"\n", cursor)
            actual, kind, size = data[cursor:end].decode().split()
            if actual != oid or kind != "blob":
                raise ValueError("invalid blob")
            cursor = end + 1 + int(size)
            raw = data[end + 1 : cursor]
            cursor += 1
            for path in names[oid]:
                parsed[path, oid] = (
                    python_info(raw, project) if project else checks.parse(path, "Markdown", raw)
                )
    return parsed


def reference(tree, docs):
    labels = Counter(label for _, doc in docs.values() for label in doc["labels"])
    present = set(tree) | {"."}
    for path in tree:
        while "/" in path:
            path = path.rsplit("/", 1)[0]
            if path in present:
                break
            present.add(path)
    return {
        p: (
            oid,
            any(
                target not in present and labels[original] != 1
                for _, target, original in doc["links"]
            ),
        )
        for p, (oid, doc) in docs.items()
        if doc["links"]
    }


class Replay:
    def __init__(self, policy, limit):
        self.policy, self.limit = policy, limit
        self.state = {}
        self.counts = dict(audits=0, required=0, hidden=0, immediate=0)

    def step(self, index, truth, onsets):
        rows = []
        required = set()
        for path, (oid, _) in truth.items():
            old = self.state.get(path)
            if not old or old["oid"] != oid or old["failed"]:
                required.add(path)
            else:
                rows.append(
                    dict(
                        name=path,
                        last=old["last"],
                        status="passed",
                        estimate_seconds=1,
                        risk_score=budget.score(old["outcomes"], 1),
                    )
                )
        audited = budget.choose(rows, self.limit, self.policy)
        executed = required | audited
        self.counts["audits"] += len(audited)
        self.counts["required"] += len(required)
        self.counts["immediate"] += len(onsets & audited)
        state = {}
        for path, (oid, failed) in truth.items():
            if path in executed:
                prior = self.state.get(path, {}).get("outcomes", [])
                state[path] = dict(
                    oid=oid,
                    failed=failed,
                    last=f"{index:08d}",
                    outcomes=budget.update(prior, "failed" if failed else "passed"),
                )
            else:
                self.counts["hidden"] += int(failed)
                state[path] = self.state[path]
        self.state = state
        return audited


def run(repo, name, imports=False):
    tip = TIPS[name]
    log = changes(repo, tip)
    parsed = documents(repo, log, name if imports else None)
    tree, docs, previous = {}, {}, {}
    arms = {n: [Replay(p, n) for p in ("oldest", "risk")] for n in (1, 3)}
    different = {1: 0, 3: 0}
    events = []
    pairs = failures = 0
    for idx, (commit, updates) in enumerate(log):
        for path, mode, oid in updates:
            docs.pop(path, None)
            if mode == "000000":
                del tree[path]
            else:
                tree[path] = (mode, oid)
                if (path, oid) in parsed and mode.startswith("100"):
                    docs[path] = (oid, parsed[path, oid])
        if idx in (0, len(log) // 2, len(log) - 1) or idx % 100 == 0:
            verify(repo, commit, tree)
        truth = import_reference(docs) if imports else reference(tree, docs)
        pairs += len(truth)
        failures += sum(f for _, f in truth.values())
        onsets = {p for p, (oid, f) in truth.items() if f and previous.get(p) == (oid, False)}
        actions = {}
        for n, policies in arms.items():
            a, b = (policy.step(idx, truth, onsets) for policy in policies)
            different[n] += int(a != b)
            actions[n] = (a, b)
        for path in sorted(onsets):
            events.append(
                dict(
                    commit=commit,
                    path=path,
                    caught={str(n): [path in a, path in b] for n, (a, b) in actions.items()},
                )
            )
        previous = truth
    return dict(
        tip=tip,
        commits=len(log),
        pairs=pairs,
        failing=failures,
        events=events,
        different=different,
        budgets={n: {p.policy: p.counts for p in policies} for n, policies in arms.items()},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for project in TIPS:
        parser.add_argument("--" + project, type=Path, required=True)
    parser.add_argument("--imports", action="store_true", help="exploratory Python symbol workload")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with args.out.open("x", encoding="utf8", newline="\n") as stream:
        for project in TIPS:
            result = run(vars(args)[project], project, args.imports)
            stream.write(json.dumps({"project": project, **result}, separators=(",", ":")) + "\n")
            stream.flush()
            print(
                project,
                result["commits"],
                len(result["events"]),
                result["different"],
                result["budgets"],
                flush=True,
            )
