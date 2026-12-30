"""Open development demonstrations. No reference answers, grades or changes to a live DB."""

import csv
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def investigate(db, case, scope, signal, check, value, at=None):
    cmd = [sys.executable, "-m", "somna", "investigate", "--db", str(db), "--json"]
    if at:
        cmd += ["--at", at]

    def step(*args):
        (row,) = json.loads(subprocess.check_output(cmd + list(args), text=True))
        h, b = row["history"], row["latest"]
        if h["ask"] != b["ask"]:
            raise RuntimeError("Different probes require separate evidence streams")
        print(" ", *args, "->", h["hypothesis"])
        if h["conflict"]:
            print("   conflict:", h["conflict"])
        if h["match"]:
            print("   similar evidence:", h["match"])
        print("   history:", h["action"])
        print("   latest: ", b["action"] if h["action"] != b["action"] else "same action")
        return row

    step("start", case, scope)
    row = step("observe", case, "first-error", signal)
    if row["history"]["ask"] != check:
        raise RuntimeError(f"Unexpected evidence request for {case}")
    if check:
        row = step("observe", case, check, value)
    if row["history"]["ask"]:
        raise RuntimeError("Investigation exceeded its budget")
    return row


def pandas(db):
    print("PANDAS | open development fixtures, simulated availability")
    cases = requests = changes = 0
    with Path(__file__).with_name("pandas.csv").open(encoding="utf8", newline="") as source:
        for event in csv.DictReader(source):
            print(event["visible_utc"], event["case"])
            row = investigate(
                db,
                event["case"],
                event["scope"],
                event["first_error"],
                event["followup"],
                event["value"],
                event["visible_utc"],
            )
            cases += 1
            requests += 1 + bool(event["followup"])
            changes += row["history"]["action"] != row["latest"]["action"]
    print(
        f"Pandas: {cases} events, {requests} observations per arm, final action differences: {changes}."
    )


def controlled(db, root):
    print("CONTROLLED | temporary Python import, never part of the historical sample")

    # Isolate the import from installed packages and project files.
    def run(code):
        return subprocess.run(
            [sys.executable, "-E", "-S", "-B", "-c", code],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )

    module = root / "somna_demo_dependency.py"
    for case in ("C1", "C2"):
        attempt = run("import somna_demo_dependency")
        if "ModuleNotFoundError: No module named 'somna_demo_dependency'" not in attempt.stderr:
            raise RuntimeError("Controlled import did not fail as expected")
        evidence = run("import importlib.util as u; print(u.find_spec('somna_demo_dependency'))")
        if evidence.returncode or evidence.stdout.strip() != "None":
            raise RuntimeError("Unexpected import probe")
        investigate(db, case, "controlled/import", "import-error", "module", "absent")
        if case == "C1":
            module.write_text("# temporary dependency\n", encoding="utf8")
            run("import somna_demo_dependency").check_returncode()
            print("  Control only: restored module, import passed. Removing it for C2.")
            module.unlink()


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        root = Path(directory)
        pandas(root / "pandas.db")
        controlled(root / "controlled.db", root)
