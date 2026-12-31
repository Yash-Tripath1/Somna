"""Single-turn Qwen CPU adapter. Only fixed categories may reach llama.cpp."""

import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

CHOICES = ("workspace", "installed")
TIMEOUT = 15


@dataclass(frozen=True)
class Advice:
    choice: str = ""
    status: str = "off"
    seconds: float = 0
    prompt_tokens: int | None = None
    output_tokens: int | None = None


def prompt(prior, change, reverse=False, caller="unknown"):
    if caller not in ("project", "third-party", "unknown"):
        raise ValueError("invalid caller category")
    if prior not in (*CHOICES, "none") or change not in (*CHOICES, "both", "unknown", "neither"):
        raise ValueError("invalid observation")
    options = [
        "workspace: check if a local file shadows the package",
        "installed: check if the installed package lacks this API",
    ]
    if reverse:
        options.reverse()
    return (
        "<|im_start|>system\nYou debug Python imports. Pick the first file to inspect. "
        "Reply with one option name only.<|im_end|>\n<|im_start|>user\n"
        "Python reports a missing API. Two modules share its name. "
        f"Failing caller: {caller}. Previously missing definition: "
        + prior
        + ". Files changed since then: "
        + change
        + ". Old evidence might be stale.\n"
        + "\n".join(options)
        + "<|im_end|>\n<|im_start|>assistant\n"
    )


def choose(prior, change, *, reverse=False, caller="unknown"):
    runtime = Path.home() / ".somna" / "qwen-cpu"
    binary = runtime / ("llama-completion.exe" if os.name == "nt" else "llama-completion")
    weights = runtime / "qwen.gguf"
    if not binary.is_file() or not weights.is_file():
        return Advice(status="unavailable")
    command = [
        str(binary),
        "--model",
        str(weights),
        "--offline",
        "-ngl",
        "0",
        "-t",
        "3",
        "-tb",
        "3",
        "-c",
        "512",
        "-n",
        "6",
        "--temp",
        "0",
        "--seed",
        "17",
        "--no-warmup",
        "--no-conversation",
        "--simple-io",
        "--no-display-prompt",
        "--perf",
        "--grammar",
        'root ::= "workspace" | "installed"',
        "-p",
        prompt(prior, change, reverse, caller),
    ]
    start = time.monotonic()
    try:
        result = subprocess.run(
            command,
            cwd=runtime,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            timeout=TIMEOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env={
                k: os.environ[k]
                for k in ("SystemRoot", "TEMP", "TMP", "HOME", "USERPROFILE", "LANG")
                if k in os.environ
            },
        )
    except (OSError, subprocess.TimeoutExpired):
        return Advice(status="failed or timed out", seconds=time.monotonic() - start)
    elapsed = time.monotonic() - start
    raw = result.stdout.decode("utf8", "replace").strip().removesuffix("[end of text]").strip()
    if result.returncode or raw not in CHOICES:
        return Advice(status="rejected", seconds=elapsed)

    def count(label):
        match = re.search(label + rb" time\s*=.*?/\s*(\d+) tokens", result.stderr)
        return int(match[1]) if match else None

    inputs, total = count(b"prompt eval"), count(b"total")
    outputs = total - inputs if inputs and total and total >= inputs else None
    return Advice(raw, "ok", elapsed, inputs, outputs)
