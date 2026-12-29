"""Cross-command behavior of network-dependent verification."""

import json
from queue import SimpleQueue

import pytest

from somna import dashboard, tasks
from somna.agent import runtime
from somna.cli import main, parser
from somna.sources import git


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "--template=", "--object-format=sha1", "-q", "-b", "main")
    for name in ["api", "middle", "consumer", "local"]:
        (root / name).mkdir()
        (root / name / "test_api.py").write_text(
            "import unittest\nclass Test(unittest.TestCase):\n def test_value(self): pass\n"
        )
    spec = '[responsibilities.{0}]\nrunner="unittest"\ntargets=["{0}"]\ndiscovery="manual"\n'
    (root / "somna.toml").write_text(
        spec.format("api")
        + 'network="live"\n'
        + spec.format("middle")
        + 'depends_on=["api"]\n'
        + spec.format("consumer")
        + 'depends_on=["middle"]\n'
        + spec.format("local")
    )
    return root, tmp_path / "state"


def args(checkout):
    return ["--repo", str(checkout[0]), "--state-dir", str(checkout[1])]


def test_batch_scoped_across_dependency_chain(checkout, capsys):
    cmd = ["run", *args(checkout), "--all", "--json", "--audit-budget", "0"]
    for first in (True, False):
        assert main(cmd) == 0
        rows = json.loads(capsys.readouterr().out)
        assert [r["ran"] for r in rows] == [True, True, True, first]
        assert [r["live_reason"] for r in rows] == ["declared", "dependency", "dependency", None]
        assert [r["decision"] for r in rows[:3]] == ["required"] * 3
    plan = tasks.plan(*checkout)
    assert [r["status"] for r in plan] == ["stale", "blocked", "blocked", "passed"]
    assert main(["run", *args(checkout), "consumer", "--with-deps", "--json"]) == 0
    assert len(json.loads(capsys.readouterr().out)) == 3
    assert main(["shadow", *args(checkout), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert not report["incomplete"] and report["selected"]["tasks"]["consumer"]["ran"]


def test_dashboard_uses_a_fresh_batch(checkout):
    options = parser().parse_args(["dashboard", *args(checkout), "--ui", "unused", "--allow-run"])
    for _ in range(2):
        previous = {"responsibilities": tasks.plan(*checkout)}
        events = SimpleQueue()
        dashboard.run_checks(options, "consumer", previous, events)
        for name in ("api", "middle", "consumer"):
            assert events.get_nowait() == ("busy", name)
            assert events.get_nowait()[1].startswith(f"log\t{name}\tpassed\t")


def test_live_failure_blocks_followers(checkout):
    root, _ = checkout
    (root / "api/test_api.py").write_text("raise AssertionError('offline')\n")
    rows = list(tasks.run_rows(*checkout, tasks.plan(*checkout), False, None))
    assert [row["status"] for row in rows] == ["failed", "blocked", "blocked", "passed"]
    assert not rows[1]["ran"] and not rows[2]["ran"]


def test_no_idle_network_loop_and_fresh_prerequisite_on_edit(checkout):
    options = parser().parse_args(["agent", *args(checkout), "--watch", "--apply"])
    events = []
    polls = 0

    class Done(Exception):
        pass

    def tick(_):
        nonlocal polls
        polls += 1
        if polls == 5:
            assert len([r for r in events if r["event"] == "result"]) == 4
            path = checkout[0] / "consumer/test_api.py"
            path.write_text(path.read_text() + "# edited\n")
        if polls == 9:
            raise Done

    with pytest.raises(Done):
        runtime.run(options, events.append, tick)
    assert [e["name"] for e in events if e["event"] == "result"] == [
        "api",
        "middle",
        "consumer",
        "local",
        "api",
        "middle",
        "consumer",
    ]


@pytest.mark.parametrize(
    "flags",
    [
        ["--apply", "--refresh-live", "5"],
        ["--watch", "--refresh-live", "5"],
        ["--watch", "--apply", "--refresh-live", "1"],
        ["--watch", "--apply", "--max-refreshes", "2"],
        ["--watch", "--apply", "--refresh-live", "5", "--max-refreshes", "33"],
    ],
)
def test_refresh_requires_explicit_bounded_execution(checkout, flags):
    assert main(["agent", *args(checkout), *flags]) == 1


def test_capped_idle_refresh_finds_change_and_recovers(checkout):
    root, _ = checkout
    # Service state lives outside the checkout. Updating it cannot trigger a file change.
    service = root.parent / "response"
    service.write_text("up")
    (root / "api/test_api.py").write_text(
        "import unittest\nfrom pathlib import Path\nclass Test(unittest.TestCase):\n"
        " def test_api(self): self.assertEqual(Path('../response').read_text(),'up')\n"
    )
    (root / "local/test_api.py").write_text("raise AssertionError('unrelated')\n")
    opts = parser().parse_args(
        [
            "agent",
            *args(checkout),
            "--watch",
            "--apply",
            "--interval",
            "1",
            "--refresh-live",
            "5",
            "--max-refreshes",
            "2",
        ]
    )
    now = 0
    events = []

    class Done(Exception):
        pass

    def tick(delay):
        nonlocal now
        now += delay
        if now == 3:
            service.write_text("down")
        if now == 8:
            service.write_text("up")
        if now == 21:
            raise Done

    with pytest.raises(Done):
        runtime.run(opts, lambda event: events.append((now, event)), tick, lambda: now)
    assert [(t, e["remaining"]) for t, e in events if e["event"] == "refresh"] == [(6, 1), (11, 0)]
    results = [e for t, e in events if e["event"] == "result"]
    assert [r["status"] for r in results if r["name"] == "api"] == ["passed", "failed", "passed"]
    assert [r["name"] for r in results].count("local") == 1
    assert [r["name"] for r in results].count("consumer") == 2


def test_invalid_mode(checkout):
    path = checkout[0] / "somna.toml"
    path.write_text(path.read_text().replace('network="live"', "network=true"))
    with pytest.raises(ValueError, match="network"):
        tasks.config(checkout[0])
