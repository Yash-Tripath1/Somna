"""Pure, bounded triage. Inputs are observed facts, never fixes or verdicts."""

from dataclasses import dataclass

# The operator supplies only the requested observation. "missing" means unavailable.
OPTIONS = {
    "first-error": (
        "runner-lost",
        "registry-login",
        "plot-set-index",
        "segfault",
        "shutdown",
        "import-error",
        "assertion",
        "other",
        "missing",
    ),
    "timing": ("over-hour", "within-hour", "missing"),
    "sibling": ("same-seven", "passed", "different", "missing"),
    "stack": ("collection", "traceback", "other", "missing"),
    "module": ("absent", "present", "missing"),
    "phase": ("setup", "tests", "missing"),
}

# Each branch gets at most one follow-up after inspecting the first error.
FOLLOWUP = {
    "runner-lost": "timing",
    "plot-set-index": "sibling",
    "segfault": "stack",
    "import-error": "module",
    "other": "phase",
    "missing": "phase",
}
IDEAS = {
    "runner-lost": "runner interruption or a workload failure",
    "registry-login": "registry access failure during setup",
    "plot-set-index": "fatal warning in plotting code or its test fixture",
    "segfault": "native worker crash during collection or execution",
    "shutdown": "runner termination",
    "import-error": "missing module or import path mismatch",
    "assertion": "changed behavior or a stale expectation",
}


@dataclass(frozen=True)
class Note:
    case: str
    signal: str
    detail: str = ""


@dataclass(frozen=True)
class Decision:
    hypothesis: str
    action: str
    ask: str = ""
    conflict: str = ""
    match: str = ""
    uncertain: bool = False


def decide(signal: str, detail: str, notes: tuple[Note, ...]) -> Decision:
    """Policy boundary. Newest first, frozen at intake. No storage or tool access."""
    last = notes[0] if notes else None
    if not signal:
        idea = IDEAS.get(last.signal, "") if last else ""
        return Decision(
            f"Possible repeat of {last.case}: {idea}" if idea else "Setup, runner or test failure",
            "Inspect the first error or runner annotation before reusing a prior explanation.",
            ask="first-error",
        )

    conflict = ""
    if last and signal in IDEAS and last.signal in IDEAS:
        if last.signal != signal:
            conflict = f"{last.case}: {last.signal} does not explain this first error ({signal})."
        elif detail and detail != "missing" and last.detail not in ("", "missing", detail):
            conflict = (
                f"{last.case}: {last.detail} changed to {detail}. Recheck the earlier theory."
            )

    match = next(
        (
            n.case
            for n in notes
            if n.signal == signal
            and signal in IDEAS
            and (not detail or (detail != "missing" and detail == n.detail))
        ),
        "",
    )
    idea = IDEAS.get(signal, "Insufficient evidence")

    def result(action, *, ask="", uncertain=False):
        return Decision(idea, action, ask, conflict, match, uncertain)

    if signal in FOLLOWUP and not detail:
        probe = FOLLOWUP[signal]
        return result(
            {
                "timing": "Compare run creation to job end (including queue time).",
                "sibling": "Check the intervening sibling job for the same seven plotting failures.",
                "stack": "Read the active frame in the worker crash stack.",
                "module": "Check the named module in the failing interpreter.",
                "phase": "Check the last recorded CI step.",
            }[probe],
            ask=probe,
        )

    if detail == "missing":
        return result("Observation unavailable. Escalate for the missing evidence.", uncertain=True)
    if signal == "registry-login":
        return result("Check registry availability and permissions before debugging tests.")
    if signal == "shutdown":
        return result("Inspect cancellation and runner shutdown records before blaming code.")
    if signal == "assertion":
        return result("Compare actual and expected values against the last green revision.")
    if signal == "runner-lost":
        if detail == "within-hour":
            return result("Check the last completed step and runner status. No hour-long pattern.")
        if match:
            return result(
                f"Compare runner telemetry with {match}. Repeated loss has no proven cause."
            )
        return result("Request runner telemetry and the last completed step. Cause unknown.")
    if signal == "plot-set-index":
        if detail == "same-seven":
            return result(
                "Treat as likely ongoing. Inspect set_index in the expected plot fixture."
            )
        if detail == "passed":
            return result(
                "Check for a new regression since the passing sibling. Verify test scope."
            )
        return result(
            "Different failures. Verify test coverage before linking incidents.", uncertain=True
        )
    if signal == "segfault" and detail in ("collection", "traceback"):
        return result(
            f"Obtain a native crash record during {detail}. Test identity is insufficient."
        )
    if signal == "import-error":
        if detail == "present":
            return result("Check module origin and import paths before installing anything.")
        if match:
            return result(f"Compare the missing dependency and environment setup with {match}.")
        return result("Verify the missing dependency against the environment manifest.")
    if detail in ("setup", "tests"):
        return result(
            f"Request the first failing {detail} step and log. Cause unknown.", uncertain=True
        )
    return result("Evidence budget exhausted. Escalate for a native crash record.", uncertain=True)
