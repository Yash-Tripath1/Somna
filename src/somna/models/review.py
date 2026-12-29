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
FOLLOWUPS = ("none", "passed", "failed", "restored_pass")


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
            and item.keys() - {"baseline"} == {"id", "clue", "cause", "followup", "match"}
            and (
                "baseline" not in item
                or isinstance(item["baseline"], str)
                and re.fullmatch("[0-9a-f]{64}", item["baseline"])
            )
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
    prior = before.get("previous_result")
    prior_key = digest([before["name"], prior[1]]) if prior else None
    previous = None
    if prior and prior[0] == "failed" and result.get("fingerprint") == before["fingerprint"]:
        last = next((c for c in reversed(cases) if c and c["match"] == prior_key), None)
        if last and last["followup"] == "none":
            if key == prior_key:
                previous = last
                previous["followup"] = result["status"]
            elif result["status"] == "passed" and key == last.get("baseline"):
                previous = last
                previous["followup"] = "restored_pass"
    current = None
    if result["status"] == "failed":
        current = case(secrets.token_hex(5), clue(result), key)
        if prior and prior[0] == "passed" and prior_key != key:
            current["baseline"] = prior_key
        elif previous and "baseline" in previous:
            current["baseline"] = previous["baseline"]
    cases.append(current)
    return current or previous


def public(item, history=()):
    result = {key: item[key] for key in ("id", "clue", "followup", "cause")}
    if item["clue"] in ("unknown", "mixed", "legacy"):
        return result
    # One vote per other task fingerprint. Do not let repeated retries dominate.
    groups = {}
    for other in history:
        if (
            other
            and other["clue"] == item["clue"]
            and other["match"] != item["match"]
            and other["cause"] != "unknown"
        ):
            groups.setdefault(other["match"], set()).add(other["cause"])
    counts = {k: sum(labels == {k} for labels in groups.values()) for k in CAUSES[:-1]}
    if sum(counts.values()):
        result["similar"] = counts
    return result


def describe(item):
    retry = item["followup"]
    suffix = "" if retry == "none" else f", same inputs later {retry}"
    if retry == "restored_pass":
        suffix = ", restoring earlier inputs passed"
    prior = ", ".join(f"{n} {k}" for k, n in item.get("similar", {}).items() if n)
    extra = f"  Previous reviews with this clue: {prior}" if prior else ""
    return f"{item['id']}  {item['cause']}  (clue: {item['clue']}{suffix}){extra}"
