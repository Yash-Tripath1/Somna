"""Deterministic L2-regularized logistic regression for advisory failure estimates."""

import json
import math

from ..core import canonical
from ..monitor import require
from .learning import FEATURES, features

SCHEMA = "failure-logit/1"
REGRESSION = "reviewed-regression/1"
REFERENCE = "isolated-ruff-file"


def probability(weights, x):
    score = weights[0] + sum(w * v for w, v in zip(weights[1:], x, strict=True))
    return 1 / (1 + math.exp(-max(-40, min(40, score))))


def fit(rows, scope):
    failures = sum(row[-1] for row in rows)
    require(
        len(rows) >= 16 and 0 < failures < len(rows),
        "need at least 16 training examples including both passes and failures",
    )
    # Batch gradient descent. Freeze constant columns at zero (no evidence of an effect).
    columns = list(zip(*rows, strict=True))[:-1]
    active = [i for i, col in enumerate(columns) if min(col) != max(col)]
    weights = [math.log(failures / (len(rows) - failures))] + [0.0] * len(FEATURES)
    for _ in range(160):
        errors = [probability(weights, r[:-1]) - r[-1] for r in rows]
        weights[0] -= sum(errors) / len(rows)
        for i in active:
            gradient = sum(x * e for x, e in zip(columns[i], errors, strict=True)) / len(rows)
            weights[i + 1] -= gradient + 0.002 * weights[i + 1]
    return dict(
        schema=SCHEMA,
        scope=scope,
        features=list(FEATURES),
        weights=[round(w, 10) for w in weights],
        examples=len(rows),
        failures=failures,
    )


def evaluate(model, rows):
    require(rows, "no evaluation examples")
    prior = model["failures"] / model["examples"]
    errors = dict(model=0.0, prevalence=0.0, recent=0.0, last=0.0)
    if model["schema"] == REGRESSION:
        # History fields describe all failures, not reviewed regression outcomes.
        errors = dict(model=0.0, prevalence=0.0)
    for row in rows:
        x, y = row[:-1], row[-1]
        estimates = (probability(model["weights"], x), prior, x[4], x[5] if x[3] else prior)
        for key, p in zip(errors, estimates[: len(errors)], strict=True):
            errors[key] += (p - y) ** 2
    return dict(
        examples=len(rows),
        failures=sum(row[-1] for row in rows),
        brier={k: round(v / len(rows), 6) for k, v in errors.items()},
    )


def save(path, model):
    with path.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(canonical(model) + "\n")


def read(path, checkout):
    require(path.is_file(), "expected a regular model file")
    with path.open("rb") as stream:
        raw = stream.read(8193)
    require(len(raw) <= 8192, "oversize model")
    try:
        model = json.loads(raw)
    except RecursionError as exc:
        raise ValueError("invalid model") from exc
    require(
        isinstance(model, dict)
        and model.get("schema") in (SCHEMA, REGRESSION)
        and model.get("features") == list(FEATURES),
        "incompatible model",
    )
    require(
        model.get("scope") == checkout
        or (model["schema"] == SCHEMA and model.get("scope") == REFERENCE),
        "model is for another checkout",
    )
    weights = model.get("weights")
    require(
        isinstance(weights, list)
        and len(weights) == len(FEATURES) + 1
        and all(type(w) in (int, float) and -100 <= w <= 100 for w in weights),
        "invalid model weights",
    )
    return model


def annotate(model, rows, choices):
    """Attach an estimate only after ranking. Do not edit task rows or scores."""
    by_name = {row["name"]: row for row in rows}
    for choice in choices:
        row = by_name[choice["name"]]
        if model["scope"] == REFERENCE and (
            row["runner"] != "ruff"
            or len(row["files"]) != 1
            or not next(iter(row["files"])).endswith(".py")
            or not row["changed"]
        ):
            choice["failure_estimate"] = None
            continue
        key = "regression_estimate" if model["schema"] == REGRESSION else "failure_estimate"
        choice[key] = round(probability(model["weights"], features(row)), 6)
