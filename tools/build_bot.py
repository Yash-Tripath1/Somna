"""Build a standalone Python 3.11+ zipapp without Somna's research dependencies."""

from importlib.metadata import distribution
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
ENTRY = """import argparse
import sys
from pathlib import Path
from subprocess import TimeoutExpired
from somna.bot import configure, execute

parser = argparse.ArgumentParser(description="Somna Python dependency bot")
configure(parser)
try:
    raise SystemExit(execute(parser.parse_args(), Path(sys.argv[0]).resolve()))
except (ValueError, OSError, TimeoutExpired) as exc:
    parser.error(str(exc))
"""


def build(target, *, demo=False):
    package = distribution("packaging")
    licenses = [f for f in package.files or () if f.name.startswith("LICENSE")]
    if not licenses:
        raise ValueError("missing packaging license files")
    target.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(target, "w", ZIP_DEFLATED) as archive:
        if demo:
            archive.write(ROOT / "trials/local_llm/demo.py", "__main__.py")
        else:
            archive.writestr("__main__.py", ENTRY)
        archive.write(ROOT / "LICENSE", "LICENSE")
        for name in (
            "__init__",
            "bot",
            "dependencies",
            "intercept",
            "resolutions",
            "api_probe",
            "models/__init__",
            "models/local",
            "models/offline",
        ):
            filename = f"somna/{name}.py"
            archive.write(ROOT / "src" / filename, filename)
        for file in package.files:
            if file in licenses or (file.parts[0] == "packaging" and file.suffix == ".py"):
                archive.write(file.locate(), str(file))


if __name__ == "__main__":
    build(ROOT / "dist" / "somna-bot.pyz")
    build(ROOT / "dist" / "somna-llm-demo.pyz", demo=True)
