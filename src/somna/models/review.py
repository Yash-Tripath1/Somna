"""Bounded failure evidence. A clue or a retry is never a confirmed cause."""

import re
import secrets

from ..core import digest
from ..monitor import require

CAUSES = ("regression", "environment", "flaky", "unknown")
CLUES = {
    "timeout": ("TimeoutExpired", "TimeoutError"),
    "connection": ("ConnectionError", "ConnectionRefusedError", "ConnectionResetError", "gaierror"),
    "dependency": ("ModuleNotFoundError", "ImportError"),
    "permission": ("PermissionError",),
    "assertion": ("AssertionError",),
    "syntax": ("SyntaxError", "IndentationError"),
}
FOLLOWUPS = ("none", "passed", "failed")


def clue(result):
    if result.get("runner") == "ruff":
        return "lint" if result.get("exit_code") == 1 else "unknown"
    # Read exception headings, not arbitrary words from test names or source lines.
    headings = set(
        re.findall(
            r"(?m)^[ \t]*(?:E[ \t]+)?(?:\w+\.)*(\w+)(?=:|[ \t]*\r?$)",
            result.get("output", "")[-4096:],
        )
    )
    signals = [key for key, names in CLUES.items() if headings.intersection(names)]
    return "mixed" if len(signals) > 1 else next(iter(signals), "unknown")


def case(identifier, signal, match=None):
    return dict(id=identifier, clue=signal, cause="unknown", followup="none", match=match)


def validate(rows, cases):
    require(isinstance(cases, list) and len(cases) == len(rows), "invalid review history")
    seen = set()
    for row, item in zip(rows, cases, strict=True):
        if not row[-1]:
            require(item is None, "pass cannot have a failure label")
            continue
        require(
            isinstance(item, dict)
            and item.keys() == {"id", "clue", "cause", "followup", "match"}
            and isinstance(item["id"], str)
            and re.fullmatch("[0-9a-f]{10}", item["id"])
            and item["id"] not in seen
            and item["cause"] in CAUSES
            and item["clue"] in (*CLUES, "lint", "legacy", "mixed", "unknown")
            and item["followup"] in FOLLOWUPS
            and (
                item["match"] is None
                or isinstance(item["match"], str)
                and re.fullmatch("[0-9a-f]{64}", item["match"])
            ),
            "invalid failure review",
        )
        seen.add(item["id"])


def observe(cases, before, result):
    key = digest([before["name"], before["fingerprint"]])
    previous = None
    if before["status"] == "failed":
        previous = next((c for c in reversed(cases) if c and c["match"] == key), None)
        if previous and previous["followup"] == "none":
            previous["followup"] = result["status"]
        else:
            previous = None
    current = None
    if result["status"] == "failed":
        current = case(secrets.token_hex(5), clue(result), key)
    cases.append(current)
    return current or previous


def public(item):
    return {key: item[key] for key in ("id", "clue", "followup", "cause")}


def describe(item):
    retry = item["followup"]
    suffix = "" if retry == "none" else f", same inputs later {retry}"
    return f"{item['id']}  {item['cause']}  (clue: {item['clue']}{suffix})"
