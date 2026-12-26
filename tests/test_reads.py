import subprocess
import sys

import pytest

from somna import reads


def test_observation(tmp_path):
    data = tmp_path / "config.ini"
    data.write_text("visible")
    output = tmp_path / "observation"
    (tmp_path / "test_probe.py").write_text(
        "import unittest, os\nfrom pathlib import Path\n"
        "class Probe(unittest.TestCase):\n"
        " def test_reads(self):\n"
        "  Path('output.txt').write_text('test')\n"
        "  os.chdir('sub')\n"
        "  assert Path('../config.ini').read_text() == 'visible'\n"
    )
    (tmp_path / "sub").mkdir()
    command = [sys.executable, "-B", "-m", "unittest", "discover", "-s", "."]
    subprocess.run(reads.instrument(command, output), cwd=tmp_path, check=True)
    assert b"config.ini" not in output.read_bytes()
    observed = reads.decode(output)
    before = {"config.ini": ["100644", "hash", 7]}
    assert reads.match(observed, before, {**before, "output.txt": ["100644", "hash", 4]}) == {
        "config.ini"
    }
    for after in ({}, {"config.ini": ["100644", "new", 7]}):
        with pytest.raises(ValueError):
            reads.match(observed, before, after)


@pytest.mark.parametrize("data", [b"", b"SOMNA-READS-1\n", b"SOMNA-READS-1\n../value\nEND\n"])
def test_bad_observation(tmp_path, data):
    output = tmp_path / "log"
    output.write_bytes(data)
    with pytest.raises(ValueError):
        reads.decode(output)
