"""One delivery per process. SQLite serializes arrivals and preserves original decisions."""

import json
import re
import sqlite3
from contextlib import closing
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from .inquiry import OPTIONS, Note, decide


def add_command(commands):
    cmd = commands.add_parser(
        "investigate", help="investigate one failure or supply a requested fact"
    )
    cmd.add_argument("--db", type=Path, default=Path(".somna-investigations.sqlite3"))
    cmd.add_argument("--at", help="decision clock (ISO 8601 with timezone, default now)")
    cmd.add_argument("--compare", action="store_true", help="also show the latest-note decision")
    cmd.add_argument("--json", action="store_true", help="write decision receipts as a JSON list")
    ops = cmd.add_subparsers(dest="op", required=True)
    start = ops.add_parser("start", help="submit a failure notification")
    start.add_argument("case", help="unique event ID")
    start.add_argument("scope", help="stable project/job or test family key")
    observe = ops.add_parser("observe", help="supply exactly the requested observation")
    observe.add_argument("case")
    observe.add_argument("check", choices=OPTIONS)
    observe.add_argument("value")
    observe.add_argument("--available", help="when evidence became visible (default decision time)")
    ops.add_parser("show", help="inspect a saved timeline without running the policy").add_argument(
        "case"
    )


def timestamp(value):
    instant = datetime.fromisoformat(value) if value else datetime.now(UTC)
    if instant.tzinfo is None:
        raise ValueError("timestamp requires a timezone")
    return instant.astimezone(UTC).isoformat(timespec="microseconds")


def deliver(db, args):
    # Take the lock before reading the clock, case state, or candidate history.
    db.execute("BEGIN IMMEDIATE")
    db.execute("""CREATE TABLE IF NOT EXISTS inquiry (
        seq INTEGER PRIMARY KEY, at TEXT NOT NULL, id TEXT NOT NULL, scope TEXT NOT NULL,
        probe TEXT NOT NULL, signal TEXT NOT NULL, detail TEXT NOT NULL,
        finished INTEGER NOT NULL, receipt TEXT NOT NULL, UNIQUE(id, probe))""")
    db.execute("CREATE INDEX IF NOT EXISTS recent ON inquiry(scope, finished, seq)")
    at = timestamp(args.at)
    if args.op == "show":
        rows = db.execute(
            "SELECT receipt FROM inquiry WHERE id=? AND at<=? ORDER BY seq", (args.case, at)
        )
        return [json.loads(row[0]) for row in rows]

    if not re.fullmatch(r"[a-zA-Z0-9_./:-]{1,128}", args.case):
        raise ValueError("use a short event ID, e.g. run-42")
    if args.op == "start":
        if not re.fullmatch(r"[a-zA-Z0-9_./:-]{1,128}", args.scope):
            raise ValueError("use a short scope, e.g. project/job")
        probe, value, available = "start", args.scope, at
    else:
        probe, value = args.check, args.value
        available = timestamp(args.available) if args.available else at
        if available > at:
            raise ValueError("observation is not yet available")
        if value not in OPTIONS[probe]:
            raise ValueError(f"{probe} expects one of {', '.join(OPTIONS[probe])}")

    rows = db.execute(
        "SELECT receipt FROM inquiry WHERE id=? AND at<=? ORDER BY seq", (args.case, at)
    )
    past = [json.loads(row[0]) for row in rows]
    for prior in past:
        if prior["probe"] == probe:
            if prior["value"] != value:
                raise ValueError("conflicting delivery; use a fresh event ID")
            return [dict(prior, duplicate=True)]

    if db.execute(
        "SELECT 1 FROM inquiry WHERE seq=(SELECT max(seq) FROM inquiry) AND at>?", (at,)
    ).fetchone():
        raise ValueError("out-of-order delivery; use a separate database for replay")
    if probe == "start":
        scope = value
        rows = db.execute(
            """SELECT id,signal,detail FROM inquiry
               WHERE scope=? AND finished=1 AND at<=? ORDER BY seq DESC LIMIT 4""",
            (scope, at),
        )
        notes = tuple(Note(*row) for row in rows)
        signal = detail = ""
    else:
        if not past:
            raise ValueError("unknown event")
        state = past[-1]
        expected = state["history"]["ask"]
        if not expected:
            raise ValueError("investigation finished; use a new event ID for new evidence")
        if probe != expected:
            raise ValueError(f"expected {expected}")
        scope = state["scope"]
        notes = tuple(Note(**note) for note in state["notes"])
        signal = value if probe == "first-error" else state["signal"]
        detail = "" if probe == "first-error" else value

    history = decide(signal, detail, notes)
    latest = decide(signal, detail, notes[:1])
    receipt = dict(
        case=args.case,
        scope=scope,
        at=at,
        available=available,
        probe=probe,
        value=value,
        signal=signal,
        detail=detail,
        notes=[asdict(n) for n in notes],
        history=asdict(history),
        latest=asdict(latest),
    )
    db.execute(
        """INSERT INTO inquiry(at,id,scope,probe,signal,detail,finished,receipt)
                  VALUES (?,?,?,?,?,?,?,?)""",
        (at, args.case, scope, probe, signal, detail, not history.ask, json.dumps(receipt)),
    )
    return [receipt]


def display(row, compare):
    suffix = " (duplicate; original receipt)" if row.get("duplicate") else ""
    print(f"{row['case']} | {row['scope']} | {row['probe']}={row['value']}{suffix}")
    if row["probe"] == "start":
        print(
            "Prior facts:",
            ", ".join(
                "/".join(filter(None, (n["case"], n["signal"], n["detail"]))) for n in row["notes"]
            )
            or "none",
        )
    for arm in ("history", "latest") if compare else ("history",):
        d = row[arm]
        if arm == "latest" and d == row["history"]:
            print("latest | identical")
            continue
        print(f"{arm} | {d['hypothesis']}")
        if d["conflict"]:
            print("Contradiction:", d["conflict"])
        if d["match"]:
            print("Similar evidence:", d["match"], "(cause unverified)")
        print("Unresolved:" if d["uncertain"] else "Next:", d["action"])
        if ask := d["ask"]:
            print(f"Awaiting: observe {row['case']} {ask} <{'|'.join(OPTIONS[ask])}>")


def execute(args):
    try:
        with closing(sqlite3.connect(args.db)) as db, db:
            rows = deliver(db, args)
            if not rows:
                raise ValueError("no visible event at that time")
    except sqlite3.Error as exc:
        raise ValueError(f"investigation database: {exc}") from exc
    if args.json:
        print(json.dumps(rows))
    else:
        for row in rows:
            display(row, args.compare)
    return 0
