"""Replay real commands across restarts. Only this fixture driver edits temporary files."""

import argparse
import os
import subprocess
import sys
import tempfile
import venv
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bot", type=Path, help="trusted standalone bot archive")
    parser.add_argument("--local", action="store_true", help="use the existing local Qwen runtime")
    args = parser.parse_args()
    launcher = [sys.executable, "-I"]
    launcher += ["-S", str(args.bot.resolve())] if args.bot else ["-m", "somna", "bot"]
    if args.local:
        launcher.append("--local")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        environment = root / ".venv"
        venv.EnvBuilder(with_pip=False).create(environment)
        python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        lib = (
            "Lib"
            if os.name == "nt"
            else f"lib/python{sys.version_info.major}.{sys.version_info.minor}"
        )
        installed = environment / lib / "site-packages" / "somna_example.py"
        (root / "pyproject.toml").write_text("[project]\ndependencies=[]\n")
        (root / "main.py").write_text("import somna_example\nprint(somna_example.render())\n")
        (root / "somna_example.py").write_text("def render(): return 'workspace'\n")
        bad = "def legacy(): return 'legacy'\n"
        good = "def render(): return 'installed'\n"
        # -I deliberately omits the checkout from the child's import path.
        cmd = [*launcher, "--", str(python), "-I", "-B", "main.py"]

        def attempt(label, code, expect):
            print(f"\n{label} | python -I -B main.py", flush=True)
            child = subprocess.run(
                cmd,
                cwd=root,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=45,
                check=False,
            )
            print(child.stdout, end="")
            print("Exit:", child.returncode)
            if child.returncode != code or expect not in child.stdout:
                raise RuntimeError("unexpected demonstration result")

        print("Controlled module API failure. A fresh process runs each step.")
        installed.write_text(bad)
        attempt("1. Missing API", 1, "Inspect installed: no static definition")
        attempt("2. Repeat with unchanged files", 1, "previous suspect: installed")
        installed.write_text(good)
        attempt("3. Fixture driver restores the installed API", 0, "environment module changed")
        installed.write_text(bad)
        attempt("4. Driver reproduces the failure", 1, "Prior recovery on this command")
        installed.write_text(good)
        attempt("5. Driver restores it again", 0, "retry passed")


if __name__ == "__main__":
    main()
