import json
from pathlib import Path

import pytest

from somna.challenge import BAD, GOOD, PY, SCRIPT, TOML
from somna.cli import main
from somna.core import Event, save
from somna.engine import publish_checkpoint
from somna.entry import KEYS, Entry
from somna.entry_audit import attribution
from somna.entry_report import validate_entry
from somna.external import design, observation, session
from somna.study import hashes, read_rows, write_rows


class Data:
    def __init__(self, files):
        self.files = files

    def file(self, path):
        if path in self.files:
            return "100644", self.files[path].encode()
        return None, None


SPEC = dict(target="tool", layout="src")


def item(text=GOOD, manifest=SCRIPT):
    return Entry.load(Data({PY: text, TOML: manifest}), SPEC)


@pytest.mark.parametrize("strategy", KEYS)
def test_relevant_distinctions(strategy):
    a = item()
    assert a.key(strategy) != item(GOOD.replace("a b", "a  b")).key(strategy)
    assert a.key(strategy) != item(BAD).key(strategy)
    assert a.key(strategy) != a.key(strategy, "next")
    assert a.key(strategy) != item(manifest=SCRIPT.replace("main", "other")).key(strategy)
    a.layout = "lib"
    assert a.key(strategy) != item().key(strategy)
    assert item(manifest=SCRIPT.replace(":main", ":main ")).key(strategy) is None
    assert (item().key(strategy) == item(manifest=SCRIPT + "# note").key(strategy)) == (
        strategy != "K0"
    )
    assert (item().key(strategy) == item("# note\n" + GOOD).key(strategy)) == (strategy == "K1-AST")


def test_static_only():
    package = "src/demo/__init__.py"
    for files, label in [
        ({package: GOOD}, "pass"),
        ({package: GOOD, PY: GOOD}, "unknown"),
        ({}, "fail"),
        ({PY: "class C:\n    def main(self): pass"}, "fail"),
        ({PY: "async def main(): pass"}, "pass"),
        ({PY: "raise RuntimeError()\n" + GOOD}, "pass"),
    ]:
        entry = Entry.load(Data({TOML: SCRIPT, **files}), SPEC)
        assert entry.check("a", "tool").result == label


def replay(sequence, key, name, path=None):
    plan, _ = design()

    def new():
        return session(SPEC, plan, key, name)

    state = new()
    records = []
    truth = []
    for i, body in enumerate(sequence, 1):
        e = Event("entry", i, str(i), str(i - 1) if i > 1 else None, i, int(i > 1), (), ())
        obj = item(body)
        o = observation(e, obj, key, True)
        row = state.step(e, o, obj, path)
        for k in ("memory", "route", "check"):
            row.pop(k)
        records.append(dict(**row, snapshot=e.snapshot, key=o.fingerprint, strategy=key))
        truth.append(vars(obj.check(e.snapshot, "tool")))
        if path:
            state = new()
            state.restore(path)
    return records, truth


@pytest.mark.parametrize("key", KEYS)
@pytest.mark.parametrize("name", ["stateful", "historical_cache", "bounded_cache"])
def test_resume_isolation_and_future(tmp_path, key, name):
    prefix = [GOOD, GOOD + "#b", GOOD, BAD, BAD, "def (", GOOD]
    expected, _ = replay(prefix, key, name)
    assert expected == replay(prefix, key, name, tmp_path / "saved.json")[0]
    assert expected == replay(prefix + [BAD], key, name)[0][:-1]
    assert expected[4]["action"] == "skip" and expected[6]["action"] == "run"
    assert expected[5]["outcome"]["result"] == "unknown"


def test_lossy_directions_and_zero_returns():
    for text, field in [([GOOD, BAD, GOOD], "false_pass"), ([BAD, GOOD], "stale_fail")]:
        rows, truth = replay(text, "lossy", "stateful")
        counts, witness = attribution("lossy", rows, truth)
        assert counts["conflicts"] == 1 and counts[field] == 1 and counts["returns"] == 0
        assert witness[0]["valid"] is False


def test_transient_lock(monkeypatch):
    attempts = []

    def move(self, dest):
        attempts.append(dest)
        if len(attempts) == 1:
            error = PermissionError()
            error.winerror = 5
            raise error

    monkeypatch.setattr(Path, "replace", move)
    assert publish_checkpoint(Path("a"), Path("b")) == 1


def test_fixture_and_rehashed_mutations(tmp_path):
    root = tmp_path / "test"
    assert main(["entry", "--fixture", "--out", str(root)]) == 0
    assert main(["validate", str(root)]) == 0
    manifest = root / "manifest.json"
    original = json.loads(manifest.read_text())
    assert original["disqualified"] == ["lossy/stateful"]
    for name, reason in [("decisions", "invalid decision"), ("reference", "reference replay")]:
        path = root / f"{name}.jsonl"
        raw = path.read_bytes()
        rows = read_rows(path)
        if name == "decisions":
            rows[0]["rows"][0]["action"] = "skip"
        else:
            rows[0]["result"] = "fail"
        path.unlink()
        write_rows(path, rows)
        save(manifest, {**original, "hashes": hashes(root)})
        with pytest.raises(ValueError, match=reason):
            validate_entry(root, None)
        path.write_bytes(raw)
