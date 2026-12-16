"""Targeted reconstruction, selected after the general trial from a known fix."""

import json
import sys
from pathlib import Path

from somna.check_cli import packet
from somna.monitor import scan
from somna.sources import git

COMMITS = [
    "82e150a13ac78a1f24de27977d8a40883bc3d6e7",
    "3dea6e363562050ae032c80a648bd88fc49381bc",
    "1af29fbfa507daa8166e7aac659e9b2ff2b47a3c",
    "4d0a4b15a935c5363563a0e0b570c4467943abb9",
]
TARGET = "docs/the_black_code_style/index.rst"


def reconstruct(repo, out):
    out.mkdir(parents=True)
    rows = []
    for i, commit in enumerate(COMMITS):
        result = scan(repo, commit, ["README.md"], out / "fast")
        full = scan(repo, commit, ["README.md"], out / "full", True)
        text = git(repo, "show", commit + ":README.md").decode()
        linked = "](" + TARGET + ")" in text
        present = bool(git(repo, "ls-tree", commit, "--", TARGET))
        found = any(item[2:] == ["missing-link", TARGET] for item in result["issues"])
        if result["evidence"] != full["evidence"] or found != (linked and not present):
            raise ValueError("reference mismatch")
        if i == 1:
            (out / "investigation.md").write_text(packet(result), encoding="utf8", newline="\n")
        result.pop("state")
        rows.append(dict(result, linked=linked, present=present, found=found))
    (out / "incident.json").write_text(
        json.dumps(rows, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    for row in rows:
        print(
            row["commit"][:8],
            row["linked"],
            row["present"],
            row["found"],
            row["reused"],
            len(row["issues"]),
        )


if __name__ == "__main__":
    reconstruct(Path(sys.argv[1]), Path(sys.argv[2]))
