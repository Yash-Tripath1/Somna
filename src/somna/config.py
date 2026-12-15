import math

import yaml

from .policies import LEGACY, REGISTRY

DEFAULT = dict(
    schema_version=1,
    source="synthetic_git",
    seeds=[11, 23, 41],
    commits=60,
    modules=8,
    checker="contract_consistency",
    policies=list(LEGACY),
    paths=["README.md", "modules/*.json"],
    random_probability=0.25,
    period=4,
    budget={"unit": "check", "limit": None},
)


def validate_config(c):
    if not isinstance(c, dict) or set(c) - {"cache_capacity"} != set(DEFAULT):
        raise ValueError("Expected configuration keys: " + ", ".join(DEFAULT))
    capacity = c.get("cache_capacity", 4)
    if type(capacity) is not int or capacity < 0:
        raise ValueError("cache_capacity must be a nonnegative integer")
    if (
        type(c["schema_version"]) is not int
        or c["schema_version"] != 1
        or c["source"] not in ("synthetic_git", "local_git")
    ):
        raise ValueError("unsupported schema or source")
    for k in ("commits", "modules", "period"):
        if type(c[k]) is not int or c[k] < 1:
            raise ValueError(f"{k} must be a positive integer")
    if not 2 <= c["modules"] <= 1000:
        raise ValueError("modules must be in [2, 1000]")
    for k, t in (("paths", str), ("policies", str), ("seeds", int)):
        x = c[k]
        if (
            not isinstance(x, list)
            or not x
            or any(type(i) is not t for i in x)
            or len(set(x)) != len(x)
        ):
            raise ValueError(f"invalid or duplicate {k}")
    if set(c["policies"]) - REGISTRY.keys() or c["checker"] not in ("contract_consistency", None):
        raise ValueError("unsupported policy or checker")
    b = c["budget"]
    if (
        not isinstance(b, dict)
        or set(b) != {"unit", "limit"}
        or b["unit"] != "check"
        or (b["limit"] is not None and (type(b["limit"]) is not int or b["limit"] < 0))
    ):
        raise ValueError("expected check budget with nonnegative integer limit or null")
    p = c["random_probability"]
    if type(p) not in (int, float) or not 0 <= p <= 1 or not math.isfinite(p):
        raise ValueError("random_probability must be in [0, 1]")
    return c


def read_config(path):
    c = yaml.safe_load(path.read_text(encoding="utf8"))
    if (
        not isinstance(c, dict)
        or c.get("source") != "synthetic_git"
        or c.get("checker") != "contract_consistency"
    ):
        raise ValueError("experiment requires synthetic_git and contract_consistency")
    return validate_config({**DEFAULT, **c})
