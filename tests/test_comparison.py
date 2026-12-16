from itertools import product

import pytest

from somna.challenge import fixture
from somna.comparison import ARMS, audit_arm, compare, reference, replay, verify
from somna.core import Evidence, Memory, Observation
from somna.policies import Rule

PLAN = dict(rounds=1, order_seed=4107, max_blob_bytes=524288, max_tree_bytes=4194304)


def test_compare(tmp_path):
    repo = tmp_path / "repo"
    plan = dict(PLAN, sources={"fixture": fixture(repo)})
    dest = tmp_path / "logs"
    report = compare(repo, plan, "fixture", dest)
    assert verify(repo, plan, dest) == report
    assert report["labels"] == {"pass": 11, "fail": 5, "unknown": 4, "na": 1}
    for arm in ARMS:
        stats = report["arms"][arm]
        # This study scores observable onsets, including the right-censored run at 15.
        assert stats["detected"] == stats["eligible"] == 4
        assert stats["censored"] == 0
    assert report["arms"]["history"]["historical"] > 0
    assert report["arms"]["git"]["blobs"] < report["arms"]["exhaustive"]["blobs"]
    assert report["arms"]["projected"]["saved"] > 0
    (dest / "summary.json").write_text("{}")
    with pytest.raises(ValueError, match="summary"):
        verify(repo, plan, dest)


def test_history_attribution_and_tampering(tmp_path):
    repo = tmp_path / "repo"
    spec = fixture(repo)
    ref = reference(repo, spec, PLAN)
    rows, _ = replay(repo, spec, PLAN, "history")
    assert rows[2]["source"] == 1
    assert rows[2]["blobs"] == 0
    assert rows[8]["source"] == 8
    assert rows[9]["source"] is None
    rows[2]["source"] = 2
    with pytest.raises(ValueError, match="invalid reuse"):
        audit_arm(rows, ref, "history")
    rows[2]["key"] = rows[1]["key"]
    with pytest.raises(ValueError, match="partition"):
        audit_arm(rows, ref, "history")


def test_oversize(tmp_path):
    repo = tmp_path / "repo"
    spec = fixture(repo)
    plan = dict(PLAN, max_blob_bytes=38)
    ref = reference(repo, spec, plan)
    rows, _ = replay(repo, spec, plan, "projected")
    assert rows[1]["outcome"]["result"] == "unknown"
    audit_arm(rows, ref, "projected")


def test_distinguishable_pass_sets():
    # Equal-length prefixes ending with identical last paid evidence.
    rule = Rule("investigation", {}, 0)

    def step(key, history, i):
        obs = Observation(i, (), True, True, key, (), "test")
        return rule.decide(
            obs, Memory(history[-1] if history else None, tuple(history)), None
        ).action

    keys = "abcdef"
    signatures = set()
    for mask in product((False, True), repeat=len(keys)):
        sequence = [
            "start",
            *(k if bit else "start" for bit, k in zip(mask, keys, strict=True)),
            "end",
        ]
        history = []
        for i, x in enumerate(sequence, 1):
            if step(x, history, i) == "run":
                history.append(Evidence(i, x, "pass", x))
        assert history[-1].fingerprint == "end"
        signature = tuple(step(k, history, len(sequence) + 1) == "skip" for k in keys)
        assert signature == mask
        signatures.add(signature)
    assert len(signatures) == 2 ** len(keys)
