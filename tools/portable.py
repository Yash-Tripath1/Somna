"""Build the portable verification tools using only Python."""

import sys
import zipfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "src" / "somna"
ENTRY = """import argparse
import sys
from subprocess import TimeoutExpired
from somna.check_cli import add_commands, execute

p = argparse.ArgumentParser(prog="somna",description="Somna portable checks")
add_commands(p.add_subparsers(dest="command",required=True))
try:
    sys.exit(execute(p.parse_args()))
except KeyboardInterrupt:
    sys.exit(130)
except (OSError, ValueError, KeyError, IndexError, TypeError, TimeoutExpired) as exc:
    print(f"somna: {exc}",file=sys.stderr)
    sys.exit(1)
"""


def build(output):
    def put(name, text):
        z.writestr(zipfile.ZipInfo(name), text.encode(), compress_type=zipfile.ZIP_DEFLATED)

    with zipfile.ZipFile(output, "x") as z:
        put("__main__.py", ENTRY)
        for mod in (
            "__init__",
            "core",
            "sources",
            "checks",
            "monitor",
            "native",
            "check_cli",
            "initialize",
            "dashboard",
            "agent/__init__",
            "agent/runtime",
            "agent/diagnosis",
            "models/local",
            "models/learning",
            "models/review",
            "models/predictor",
            "models/__init__",
            "models/priority",
            "workspace",
            "tasks",
            "budget",
            "reads",
            "discovery",
            "shadow",
        ):
            put(f"somna/{mod}.py", (SOURCE / f"{mod}.py").read_text(encoding="utf8"))


if __name__ == "__main__":
    build(sys.argv[1])
