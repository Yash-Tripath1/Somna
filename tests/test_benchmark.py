import json
from pathlib import Path

import pytest

from somna.audit import audit, economics
from somna.benchmark import load_plan
from somna.cli import main
from somna.core import save
from somna.memory_report import run_memory
from somna.study import read_rows
from somna.traces import freeze


def test_frozen_fixture_audit(tmp_path):
    folder = tmp_path / "experiments" / "batch_02"
    folder.mkdir(parents=True)
    (tmp_path / "docs").mkdir()
    protocol = Path("docs/batch_02_protocol.md")
    (tmp_path / protocol).write_bytes(protocol.read_bytes())
    path = folder / "pilot.json"
    config = json.loads(Path("experiments/batch_02/pilot.json").read_text())
    config.update(
        compatibility_seeds=[11], compatibility_commits=3, fresh_seeds=[29], commits=6, repeats=1
    )
    save(path, config)
    inputs = tmp_path / "inputs.jsonl"
    freeze(load_plan(path), inputs)
    batches = read_rows(inputs)
    assert len(batches) == 4
    assert all(len(b["frames"]) == 6 for b in batches[1:])
    root = tmp_path / "study"
    run_memory(folder, inputs, root)
    assert main(["validate", str(root)]) == 0
    assert main(["report", str(root), "--out", str(tmp_path / "report.html")]) == 0
    assert (tmp_path / "report.html").read_bytes() == (root / "report.html").read_bytes()
    assert main(["memory", "--inputs", str(inputs), "--out", str(root)]) == 1
    metadata = root / "measurement.json"
    data = json.loads(metadata.read_text())
    data["logical_hash"] = "invalid"
    save(metadata, data)
    with pytest.raises(ValueError, match="hash mismatch"):
        audit(root)


def test_threshold_interpretation():
    assert economics([1000], [2000], 0)["threshold_us"] is None
    assert economics([1000], [2000], 2)["threshold_us"] == 0.5
    assert economics([2000], [1000], 1)["threshold_us"] == -1
    assert economics([1000], [2000], -2)["threshold_us"] == -0.5
