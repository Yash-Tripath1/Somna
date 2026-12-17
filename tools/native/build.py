"""Build the optional standalone helper after its safety tests pass."""

import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


def build():
    source = Path(__file__).resolve().with_name("read.rs")
    dest = source.parents[2] / "dist"
    dest.mkdir(exist_ok=True)
    suffix = ".exe" if os.name == "nt" else ""
    output = dest / ("somna-reader" + suffix)
    base = ["rustc", "--edition=2021", "-D", "warnings", str(source)]
    with TemporaryDirectory(dir=dest) as tmp:
        folder = Path(tmp)
        tests = folder / ("tests" + suffix)
        subprocess.run([*base, "--test", "-o", tests], check=True)
        subprocess.run([tests], cwd=folder, check=True)
        candidate = folder / output.name
        subprocess.run([*base, "-O", "-o", candidate], check=True)
        candidate.replace(output)
    print(output)


if __name__ == "__main__":
    build()
