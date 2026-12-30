import json
import subprocess
import sys

import pytest

from somna.cli import main
from somna.inquiry import OPTIONS, decide


@pytest.fixture
def send(tmp_path, capsys):
    def invoke(command, *, time="10:00", error=""):
        args = [
            "investigate",
            "--db",
            str(tmp_path / "state.db"),
            "--json",
            "--at",
            f"2026-12-01T{time}:00Z",
            *command.split(),
        ]
        code = main(args)
        output = capsys.readouterr()
        if error:
            assert code == 1 and error in output.err, output
            return
        assert code == 0, output.err
        return json.loads(output.out)

    return invoke


def test_restart_and_duplicate(tmp_path):
    def run(*args):
        cmd = [
            sys.executable,
            "-m",
            "somna",
            "investigate",
            "--json",
            "--db",
            str(tmp_path / "process.db"),
            *args,
        ]
        return json.loads(subprocess.check_output(cmd, text=True))

    (start,) = run("start", "one", "ci")
    assert start["history"]["ask"] == "first-error"
    (mid,) = run("observe", "one", "first-error", "runner-lost")
    assert mid["history"]["ask"] == "timing"
    (end,) = run("observe", "one", "timing", "over-hour")
    assert end["history"]["ask"] == ""
    assert run("start", "one", "ci") == [dict(start, duplicate=True)]
    assert run("show", "one") == [start, mid, end]


def test_clock_and_visibility(send):
    send("start a ci")
    send(
        "observe a first-error runner-lost --available 2026-12-01T12:01:00+02:00",
        error="not yet available",
    )
    send("observe a timing over-hour", error="expected first-error")
    send("observe a first-error adjudicated-fix", error="expects one")
    send("observe a first-error runner-lost", time="10:01")
    send("observe a timing over-hour", time="10:02")
    assert len(send("show a", time="10:01")) == 2
    send("show a", time="09:59", error="no visible event")
    send("start b ci", time="10:01", error="out-of-order")
    send("observe a timing over-hour", time="10:01", error="out-of-order")
    send("start b ci", time="10:03")
    send("start b ci", time="10:01", error="out-of-order")
    send("start c ci", time="10:04")
    send("observe c first-error other", time="10:05")
    send("observe c phase missing", time="10:06")
    assert len(send("show a", time="10:02")) == 3


def test_interleaved_investigations_freeze_on_arrival(send):
    send("start a ci")
    send("start b ci")
    send("observe b first-error registry-login")
    assert not send("observe a first-error runner-lost")[0]["notes"]
    assert not send("start other project")[0]["notes"]
    (newest,) = send("start c ci")
    assert [n["case"] for n in newest["notes"]] == ["b"]
    assert send("observe b first-error registry-login")[0]["duplicate"]
    send("observe b first-error assertion", error="conflicting")
    send("start b new", error="conflicting")
    send("observe b phase setup", error="finished")


def test_history_challenges_latest_without_overriding_current_evidence(send):
    send("start a ci")
    send("observe a first-error runner-lost")
    send("observe a timing over-hour")
    send("start b ci")
    (login,) = send("observe b first-error registry-login")
    assert "runner-lost" in login["history"]["conflict"]
    assert "registry" in login["history"]["action"]
    send("start c ci")
    send("observe c first-error runner-lost")
    (end,) = send("observe c timing over-hour")
    assert end["history"]["match"] == "a"
    assert not end["latest"]["match"]
    assert end["history"]["action"] != end["latest"]["action"]
    assert end["history"]["conflict"] == end["latest"]["conflict"]
    send("start d ci")
    send("observe d first-error runner-lost")
    (early,) = send("observe d timing within-hour")
    assert early["history"]["conflict"] and not early["history"]["match"]


def test_bounded_retrieval_and_irrelevant_history(send):
    for i in range(6):
        send(f"start {i} ci")
        send(f"observe {i} first-error assertion")
    assert [n["case"] for n in send("start now ci")[0]["notes"]] == ["5", "4", "3", "2"]
    (result,) = send("observe now first-error registry-login")
    assert result["history"] == result["latest"]


def test_budget_and_unknown(send):
    send("start lost ci")
    send("observe lost first-error missing")
    (answer,) = send("observe lost phase missing")
    assert answer["history"]["uncertain"] and not answer["history"]["ask"]
    send("observe lost module absent", error="finished")
    assert len(send("show lost")) == 3


def test_all_branches_stop_after_two_observations():
    for signal in OPTIONS["first-error"]:
        first = decide(signal, "", ())
        if first.ask:
            for detail in OPTIONS[first.ask]:
                end = decide(signal, detail, ())
                assert not end.ask and end.action
                if detail == "missing":
                    assert end.uncertain
        else:
            assert first.action and signal in {"shutdown", "registry-login", "assertion"}
