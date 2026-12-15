"""Synthetic entry-point challenges. The deliberately lossy key lives only here."""

from .sources import git

SCRIPT = '[project.scripts]\ntool = "demo:main"\n'
GOOD = "def main():\n    return 'a b'\n"
BAD = "def gone(): pass\n"
PY = "src/demo.py"
TOML = "pyproject.toml"
STEPS = [
    ("A", {TOML: SCRIPT, PY: GOOD}, "pass"),
    ("B", {PY: GOOD + "def helper(): pass\n"}, "pass"),
    ("A returns", {PY: GOOD}, "pass"),
    ("irrelevant", {"notes": "changed"}, "pass"),
    ("TOML comment", {TOML: SCRIPT + "# harmless\n"}, "pass"),
    ("Python comment", {PY: "# hello\n" + GOOD}, "pass"),
    ("literal whitespace", {PY: GOOD.replace("a b", "a  b")}, "pass"),
    ("function removed", {PY: BAD}, "fail"),
    ("failure persists", {"notes": "again"}, "fail"),
    ("function restored", {PY: GOOD}, "pass"),
    ("different name", {TOML: SCRIPT.replace(":main", ":other")}, "fail"),
    ("restore binding", {TOML: SCRIPT}, "pass"),
    ("renamed", {PY: None, "src/moved.py": GOOD}, "fail"),
    ("follow rename", {TOML: SCRIPT.replace("demo:", "moved:")}, "pass"),
    ("removed", {"src/moved.py": None}, "fail"),
    ("dynamic", {TOML: '[project]\ndynamic=["scripts"]\n'}, "unknown"),
    ("malformed TOML", {TOML: "[project"}, "unknown"),
    ("malformed Python", {TOML: SCRIPT, PY: "def ("}, "unknown"),
    ("script absent", {TOML: "[project]\n"}, "na"),
    ("binding whitespace", {TOML: SCRIPT.replace(":main", ":main ")}, "unknown"),
    ("restored", {TOML: SCRIPT, PY: GOOD}, "pass"),
]


def fixture(repo):
    repo.mkdir()
    git(repo, "init", "--template=", "--object-format=sha1", "-q", "-b", "main")
    data = bytearray()
    for i, (_, changes, _) in enumerate(STEPS):
        data.extend(
            f"commit refs/heads/main\ncommitter Fixture <fixture@example.invalid> {1609459200 + i} +0000\ndata 1\nx\n".encode()
        )
        for path, body in changes.items():
            if body is None:
                data.extend(f"D {path}\n".encode())
            else:
                data.extend(f"M 100644 inline {path}\ndata {len(body.encode())}\n{body}\n".encode())
        data.extend(b"\n")
    git(repo, "fast-import", "--quiet", data=bytes(data))
    ids = git(repo, "rev-list", "--first-parent", "--reverse", "HEAD").decode().splitlines()
    return dict(commits=ids, base=None, head=ids[-1], layout="src", target="tool")
