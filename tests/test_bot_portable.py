import os
import subprocess
import sys
from pathlib import Path


def test_zipapp_hook_without_site_packages(tmp_path):
    script = Path(__file__).resolve().parents[1] / "tools/build_bot.py"
    app = tmp_path / "somna bot.pyz"
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from pathlib import Path; from build_bot import build; "
            "import sys; build(Path(sys.argv[1]))",
            str(app),
        ],
        cwd=script.parent,
        check=True,
    )
    repo = tmp_path / "project"
    repo.mkdir()
    (repo / "requirements.txt").write_text("example-missing>=1")
    site = "Lib" if os.name == "nt" else "lib/python3.11"
    (repo / ".venv" / site / "site-packages").mkdir(parents=True)
    (repo / ".venv/pyvenv.cfg").write_text("version = 3.11.9\n")
    (repo / "somna.py").write_text("raise RuntimeError('untrusted project')")

    def run(*cmd):
        result = subprocess.run(cmd, cwd=repo, text=True, capture_output=True, check=False)
        assert result.returncode == 0, result.stderr
        return result

    run("git", "init", "-q")
    cmd = [sys.executable, "-I", "-S", str(app)]
    run(*cmd, "--install")
    result = run("git", "hook", "run", "post-merge", "--", "0")
    assert "example-missing>=1, missing" in result.stdout + result.stderr
    run(*cmd, "--remove")
    assert not (repo / ".git/hooks/post-merge").exists()


def test_demo_uses_temporary_fixtures_without_weights(tmp_path):
    script = Path(__file__).resolve().parents[1] / "tools/build_bot.py"
    app = tmp_path / "example.pyz"
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from pathlib import Path; from build_bot import build; "
            "import sys; build(Path(sys.argv[1]), demo=True)",
            str(app),
        ],
        cwd=script.parent,
        check=True,
    )
    output = subprocess.check_output(
        [sys.executable, "-I", "-S", str(app), "--rules"], cwd=tmp_path, text=True
    )
    assert "Model attempts 0" in output and "final leads matched 6/6" in output
    assert "Runtime origin unconfirmed" in output
    assert "selected: unresolved" in output
    assert list(tmp_path.iterdir()) == [app]
