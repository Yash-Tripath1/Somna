"""Construct Batch 02 inputs once. Never call a checker during construction."""

import json
import random
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

from .engine import clock, elapsed
from .sources import generate, git, history, read_inputs
from .study import require, write_rows


def variants(plan):
    for seed in plan["compatibility_seeds"]:
        yield seed, "legacy", None, plan["compatibility_commits"]
    for seed in plan["fresh_seeds"]:
        for label, p in plan["variants"].items():
            yield seed, label, p, plan["commits"]


def paired(repo, seed, p, count):
    repo.mkdir()
    git(repo, "init", "-q", "--template=", "--object-format=sha1", "-b", "main")
    draws = random.Random(f"changes:{seed}")
    style = random.Random(f"style:{seed}")
    stream = bytearray()
    state = 0
    for i in range(count):
        changes = {}
        if i == 0:
            changes["README.md"] = "somna-example: cli --file\n"
        if i and draws.random() < 0.25:
            changes["notes.txt"] = f"note {i}\n"
        else:
            if i:
                state = (state + draws.randrange(1, 10)) % 10
            exports = [f"extra{state}"] + (["file"] if state < 8 else [])
            suffix = "" if style.random() < p else " " * (i + 1)
            changes["modules/cli.json"] = json.dumps(dict(exports=exports, requires=[])) + suffix
        title = f"Revision {i + 1}"
        stream.extend(
            (
                f"commit refs/heads/main\ncommitter Fixture <fixture@example.invalid> {1609459200 + 60 * i} +0000\n"
                f"data {len(title)}\n{title}\n"
            ).encode()
        )
        for path, value in sorted(changes.items()):
            stream.extend(f"M 100644 inline {path}\ndata {len(value)}\n{value}\n".encode())
        stream.extend(b"\n")
    git(repo, "fast-import", "--quiet", data=bytes(stream))


def build_one(spec):
    seed, label, p, count = spec
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        start = clock()
        if p is None:
            generate(repo, seed, count, 8)
        else:
            paired(repo, seed, p, count)
        generation = elapsed(start)["wall_ns"]
        start = clock()
        t = history(repo, f"{label}-{seed}", count)
        discovery = elapsed(start)["wall_ns"]
        start = clock()
        frames = [dict(event=asdict(e), files=read_inputs(repo, e.snapshot)) for e in t.events]
        loading = elapsed(start)["wall_ns"]
    return dict(
        seed=seed,
        variant=label,
        scope=t.scope(),
        frames=frames,
        offline=dict(generation_ns=generation, discovery_ns=discovery, loading_ns=loading),
    )


def freeze(plan, path):
    require(not path.exists(), "choose a new input file")
    path.parent.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        write_rows(path, pool.map(build_one, variants(plan)))
