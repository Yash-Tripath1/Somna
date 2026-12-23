"""Recount task decisions and check the shadow pilot records without running tests."""

import json
from pathlib import Path

ROOT = Path(__file__).parent


def audit(report):
    selected, full = report["selected"], report["full"]
    left, right = selected["tasks"], full["tasks"]
    if (
        report["schema"] != "shadow/1"
        or not left
        or left.keys() != right.keys()
        or report["incomplete"]
    ):
        raise ValueError("incomplete comparison")
    misses, disagreements = [], []
    for name, item in left.items():
        other = right[name]
        if (
            item["fingerprint"] != other["fingerprint"]
            or not other["ran"]
            or {item["status"], other["status"]} - {"passed", "failed"}
            or (not item["ran"] and item["status"] != "passed")
        ):
            raise ValueError(name)
        if item["status"] != other["status"]:
            (disagreements if item["ran"] else misses).append(name)
    delta = round(full["seconds"] - selected["seconds"], 6)
    if (
        sorted(misses) != report["missed"]
        or sorted(disagreements) != report["disagreements"]
        or delta != report["saved_seconds"]
    ):
        raise ValueError("inconsistent report")
    return delta


def main():
    for name in ("implementation", "harness"):
        report = json.loads((ROOT / (name + ".json")).read_text())
        saved = audit(report)
        print(name, "signed seconds", saved, "missed", report["missed"])
        for arm in ("selected", "full"):
            group = report[arm]
            runners = sum(item.get("seconds", 0) for item in group["tasks"].values())
            print(
                arm,
                group["seconds"],
                "non-runner wall seconds",
                round(group["seconds"] - runners, 3),
            )
    rows = [json.loads(line) for line in (ROOT / "controls.jsonl").read_text().splitlines()]
    for declared in (True, False):
        group = [r for r in rows if r["declared"] is declared]
        if [r["full"]["tasks"]["unit"]["status"] for r in group] != [
            "passed",
            "passed",
            "failed",
            "passed",
            "failed",
            "passed",
        ]:
            raise ValueError("unexpected control outcomes")
        print(
            "declared",
            declared,
            "signed seconds",
            round(sum(audit(r) for r in group), 3),
            "missed",
            [r["step"] for r in group if r["missed"]],
        )


if __name__ == "__main__":
    main()
