"""Failure triage. No model input or suggestion can affect the task verdict."""

import re
from time import monotonic

from ..models import local

DIRECT = {
    "ModuleNotFoundError": "Verify the missing package is installed in the runner's interpreter.",
    "SyntaxError": "Inspect the reported line and the preceding expression for incomplete syntax.",
    "FileNotFoundError": "Check the missing file and the runner's working directory.",
    "ConnectionRefusedError": "Check that the expected service is listening at the configured address.",
    "TimeoutError": "Check which operation timed out and whether its dependency is available.",
}
REVIEW = "Inspect the first failing test and its traceback in the runner output."


def add_options(cmd):
    group = cmd.add_argument_group("optional local failure triage")
    group.add_argument(
        "--model",
        metavar="ALIAS",
        help="ask a trusted local llama.cpp server to prioritize competing failure signals",
    )
    group.add_argument("--model-port", type=int, help="127.0.0.1 port, default 8080")
    group.add_argument(
        "--max-model-calls", type=int, help="attempts per process, 0 to 16, default 1"
    )


def session(args):
    if args.model is None:
        if args.model_port is not None or args.max_model_calls is not None:
            raise ValueError("model settings require --model")
    elif not (getattr(args, "apply", False) or getattr(args, "allow_run", False)):
        raise ValueError("--model requires --apply or dashboard --allow-run")
    return Triage(
        args.model,
        8080 if args.model_port is None else args.model_port,
        1 if args.max_model_calls is None else args.max_model_calls,
    )


class Triage:
    def __init__(self, model=None, port=8080, limit=1):
        if model is not None:
            local.validate(model, port)
        if type(limit) is not int or not 0 <= limit <= 16:
            raise ValueError("--max-model-calls must be between 0 and 16")
        self.model = model
        self.port = port
        self.remaining = limit
        self.memory = {}

    def inspect(self, result):
        if not result["ran"] or result["status"] != "failed":
            return None
        if result["runner"] == "ruff":
            return dict(
                source="rules", next_check="Review Ruff's rule code and reported file location."
            )
        output = result.get("output", "")[-4096:]
        for name, hint in DIRECT.items():
            if re.search(rf"\b{name}\b", output):
                return dict(source="rules", focus=name, next_check=hint)
        labels = local.signals(output)
        if len(labels) > 1 and "assertion" in labels:
            labels.remove("assertion")
        if not labels:
            return dict(source="rules", reason="no_signal", next_check=REVIEW)
        if len(labels) == 1:
            return dict(source="rules", focus=labels[0], next_check=local.ACTIONS[labels[0]])
        evidence = local.Evidence(
            result["runner"],
            tuple(labels),
            bool(result["live_reason"]),
            bool(
                result["changed"] or result["environment_changed"] or result["changed_dependencies"]
            ),
        )
        fallback = dict(source="rules", signals=labels, next_check=REVIEW)
        if not self.model:
            return dict(fallback, reason="model_off")
        key = (result["name"], result["fingerprint"], evidence.labels, evidence.live)
        if key in self.memory:
            focus = self.memory[key]
            return dict(
                source="session", focus=focus, signals=labels, next_check=local.ACTIONS[focus]
            )
        if not self.remaining:
            return dict(fallback, reason="budget_exhausted")
        self.remaining -= 1
        start = monotonic()
        suggestion = local.suggest(self.model, self.port, evidence)
        seconds = round(monotonic() - start, 3)
        if "error" in suggestion:
            return dict(fallback, reason=suggestion["error"], model_seconds=seconds)
        self.memory[key] = suggestion["focus"]
        return dict(source="model", signals=labels, model_seconds=seconds, **suggestion)


def explain(advice):
    source = {
        "model": "Model suggestion",
        "session": "Previous model suggestion",
        "rules": "Runner hint",
    }[advice["source"]]
    reason = advice.get("reason") or advice.get("focus")
    if reason:
        source += f" ({reason.replace('_', ' ')})"
    return f"{source}  {advice['next_check']}"
