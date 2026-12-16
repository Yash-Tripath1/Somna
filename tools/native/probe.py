"""Compare the current scanner responsibility's inputs, including Git and IPC."""

import hashlib
import io
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

from somna import tasks, workspace
from somna.sources import git


def native(repo, scopes, binary):
    raw = git(repo, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
    paths = [
        p.decode()
        for p in sorted(set(raw.split(b"\0")))
        if p and workspace.included(p.decode(), scopes)
    ]
    payload = b"".join(p.encode() + b"\0" for p in paths)
    proc = subprocess.run(
        [binary], cwd=repo, input=payload, stdout=subprocess.PIPE, timeout=30, check=True
    )
    stream = io.BytesIO(proc.stdout)
    entries = {}
    for path in paths:
        flag = stream.read(1)
        length = stream.read(8)
        if flag not in (b"\0", b"\1") or len(length) != 8:
            raise ValueError("invalid frame")
        size = int.from_bytes(length, "little")
        data = stream.read(size)
        if len(data) != size:
            raise ValueError("truncated file")
        mode = "100755" if flag == b"\1" else "100644"
        entries[path] = [mode, hashlib.sha256(data).hexdigest(), size]
    if stream.read(1):
        raise ValueError("unexpected bytes")
    return entries


def run(binary):
    repo = workspace.root(Path.cwd())
    config = tasks.config(repo)["scanner"]
    scopes = config["targets"] + config["inputs"]
    arms = {
        "python": lambda: workspace.snapshot(repo, scopes)[0],
        "hybrid": lambda: native(repo, scopes, binary),
    }
    reference = arms["python"]()
    if not reference or arms["hybrid"]() != reference:
        raise ValueError("warm-up mismatch or empty inputs")
    rows = []
    for i in range(6):
        row = {}
        for name in list(arms)[:: (-1 if i % 2 else 1)]:
            start = time.perf_counter_ns()
            actual = arms[name]()
            row[name] = round((time.perf_counter_ns() - start) / 1e6, 3)
            if actual != reference:
                raise ValueError(f"{name} disagreed with the initial input snapshot")
        rows.append(row)
    print(
        json.dumps(
            dict(
                head=git(repo, "rev-parse", "HEAD").decode().strip(),
                files=len(reference),
                bytes=sum(e[2] for e in reference.values()),
                rounds_ms=rows,
                median_ms={k: statistics.median(r[k] for r in rows) for k in arms},
                hybrid_wins=sum(r["hybrid"] < r["python"] for r in rows),
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(strict=True))
