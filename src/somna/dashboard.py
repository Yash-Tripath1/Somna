"""Terminal transport and worker for the Rust dashboard. No project-supplied UI binaries."""

import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from queue import Empty, SimpleQueue

from . import tasks, workspace
from .agent import diagnosis
from .models.priority import breakdown, rank


def add_command(commands, interval):
    cmd = commands.add_parser("dashboard", help="open the live Rust worktree dashboard")
    cmd.add_argument("--repo", type=Path, default=Path("."))
    cmd.add_argument("--state-dir", type=Path)
    cmd.add_argument("--reader", type=Path, help="absolute path to a trusted reader")
    cmd.add_argument("--ui", type=Path, required=True, help="absolute path to trusted somna-ui")
    cmd.add_argument("--interval", type=interval, default=3, help="poll seconds, default 3")
    mode = cmd.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="print a plain frame and exit")
    mode.add_argument(
        "--allow-run", action="store_true", help="enable confirmed checks in trusted projects"
    )
    diagnosis.add_options(cmd)
    cmd.set_defaults(worktree=True, scope=[])


def field(value):
    # Keep project-controlled text out of the terminal control and framing alphabets.
    text = str(value)
    if len(text) > 1024:
        text = text[:1021] + "..."
    return text.encode("unicode_escape").decode("ascii").replace("\\\\", "\\")


def record(*fields):
    return "\t".join(map(field, fields)) + "\n"


def explanation(row):
    state = row["status"]
    if state == "blocked":
        waiting = ", ".join(row["waiting_for"])
        if waiting:
            return f"Needs a pass from {waiting} before this check can run."
        return "Check the missing or unsupported inputs and tools listed above."
    if row.get("live_reason") and state == "stale":
        return "Network data can change independently of files. Recheck for this batch."
    return {
        "passed": "The tracked inputs still match a successful run. No rerun needed.",
        "new": "Run this check to establish a result for the current inputs.",
        "stale": "The previous result covers different inputs. Run again to check this version.",
        "failed": "The last run failed. Review its output in the run log if available.",
        "incomplete": "This run is in progress or was interrupted. Wait for any active run to finish.",
        "timeout": "The check exceeded its time limit. Review its duration and timeout.",
        "unstable": "Inputs may have changed during the run. Retry once edits have stopped.",
        "unconfirmed": "Somna could not verify all the inputs. Review the runner output.",
    }.get(state, "No reusable pass. Review the last run.")


def details(row):
    state = row["status"]
    if row["blocked"]:
        yield "Blocked by " + ", ".join(row["blocked"])
    elif row.get("live_reason") and state == "stale":
        yield "Live network check"
    elif row["reset_reason"]:
        yield "Reset / " + row["reset_reason"]
    elif row["environment_changed"]:
        yield "Environment changed"
    elif state == "passed":
        yield "Inputs match"
    elif state == "new":
        yield "First verification"
    elif row["changed"]:
        count = len(row["changed"])
        yield "1 input changed" if count == 1 else f"{count} inputs changed"
    elif row["changed_dependencies"]:
        yield "Prerequisites changed"
    elif state == "stale":
        yield "Configuration or runner changed"
    else:
        yield "Last run / " + state
    yield explanation(row)
    if row["changed_dependencies"]:
        yield "Updated / " + ", ".join(row["changed_dependencies"])
    if row["environment_changed"]:
        yield "Check settings / " + ", ".join(row["env_inputs"])
    if state != "new":
        yield from ("~ " + path for path in row["changed"][:20])
        if len(row["changed"]) > 20:
            yield f"+ {len(row['changed']) - 20} more inputs"
    yield "Command / python " + " ".join(row["command"][1:])
    if row["estimate_seconds"] is not None:
        samples = row["cost_samples"]
        unit = "sample" if samples == 1 else "samples"
        yield f"Estimate / {seconds(row['estimate_seconds'])}s from {samples} {unit}"
    if row["depends_on"]:
        yield "Requires / " + ", ".join(row["depends_on"])
    if row["fallback"]:
        yield "Discovery fallback / " + str(row["fallback"])
    yield f"Inputs / {len(row['discovered'])} discovered   {len(row['runtime_inputs'])} traced"
    if row["last"]:
        yield "Last check / " + row["last"]
    if row["recent_checks"]:
        yield f"Recent failures / {row['recent_failures']} of {row['recent_checks']} checks"


def seconds(n):
    return "-" if n is None else f"{n:.2f}"


def snapshot(repo, report):
    findings = report.get("issues", [])
    yield record(
        "reset",
        repo.name,
        report.get("commit", "-")[:10],
        report.get("reader", "-"),
        report.get("files", "-"),
        len(report.get("parsed", [])),
        len(report.get("reused", [])),
        time.strftime("%H:%M:%S"),
        report.get("plan_error", ""),
    )
    rows = report.get("responsibilities", [])
    ranked = rank(rows, set())
    for row in rows:
        hint = []
        if ranked and row["name"] == ranked[0]["name"]:
            choice = ranked[0]
            hint = [f"Agent suggests this first / points from {breakdown(choice)}"]
        reason, meaning, *more = details(row)
        yield record(
            "task",
            row["name"],
            row["status"],
            row["runner"],
            seconds(row["estimate_seconds"]),
            reason,
            meaning,
            *hint,
            *more,
        )
    for path, line, code, detail in findings[:200]:
        yield record("issue", f"{path}:{line}" if line else path, code, "", "", code, detail)
    if len(findings) > 200:
        yield record(
            "issue", f"+ {len(findings) - 200} more", "more", "", "", "See somna check --worktree"
        )


def run_checks(args, target, previous, events):
    if not args.allow_run:
        raise ValueError("run controls disabled")
    if not hasattr(args, "triage"):
        args.triage = diagnosis.session(args)
    shown = {r["name"]: r["fingerprint"] for r in previous.get("responsibilities", [])}
    if not shown or (target != "*" and target not in shown):
        raise ValueError("no matching check")
    names = [] if target == "*" else [target]
    rows = tasks.plan(args.repo, args.state_dir, names, reader=args.reader, with_deps=True)
    if (not names and set(shown) != {r["name"] for r in rows}) or any(
        shown.get(r["name"]) != r["fingerprint"] for r in rows
    ):
        raise ValueError("Inputs changed. Refresh and confirm again.")
    batch = tasks.new_batch()
    for row in rows:
        name = row["name"]
        events.put(("busy", name))
        # Re-plan after each prerequisite, including any inputs learned by tracing.
        current = tasks.plan(args.repo, args.state_dir, [name], reader=args.reader, batch=batch)[0]
        if current["command"] != row["command"] or current["checkout"] != row["checkout"]:
            raise ValueError("Check changed. Refresh and confirm again.")
        result = tasks.run_one(
            args.repo,
            args.state_dir,
            name,
            target == name,
            current,
            reader=args.reader,
            batch=batch,
        )
        state = result["status"]
        if not result["ran"] and state == "passed":
            state = "reused"
        lines = result.get("output", "").splitlines()[-40:]
        info = lines or result["blocked"] or ["No output"]
        advice = args.triage.inspect(result)
        if advice:
            info = [diagnosis.explain(advice), *info]
        events.put(
            (
                "log",
                record(
                    "log",
                    name,
                    state,
                    time.strftime("%H:%M:%S"),
                    seconds(result.get("seconds")),
                    *info,
                ),
            )
        )


def update(args, target, previous, events):
    from .check_cli import inspect

    if target:
        try:
            run_checks(args, target, previous, events)
        except (ValueError, OSError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
            events.put(
                ("log", record("log", "Run stopped", "error", time.strftime("%H:%M:%S"), "-", exc))
            )
    try:
        return inspect(args)
    except (ValueError, OSError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
        return {"plan_error": str(exc)}


def draw(ui, size, key, busy, allow, color, updates):
    width, height = size
    ui.stdin.writelines(updates)
    ui.stdin.write(record("draw", max(1, width - 1), height, key, busy, int(allow), int(color)))
    ui.stdin.flush()
    action, sep, screen = ui.stdout.readline().rstrip("\r\n").partition("\t")
    if not sep:
        raise ValueError("dashboard stopped or incompatible UI binary")
    return action, screen.split("\x1e")


@contextmanager
def terminal():
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValueError("use an interactive terminal or --once")
    if os.name == "nt":
        import ctypes
        import msvcrt

        console = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdout.fileno()))
        mode = ctypes.c_ulong()
        if not console.GetConsoleMode(handle, ctypes.byref(mode)) or not console.SetConsoleMode(
            handle, mode.value | 4
        ):
            raise OSError("enable virtual terminal support or use --once")

        def restore():
            console.SetConsoleMode(handle, mode.value)

        def read():
            if not msvcrt.kbhit():
                return ""
            key = msvcrt.getwch()
            if key in ("\0", "\xe0"):
                return {"H": "up", "P": "down"}.get(msvcrt.getwch(), "other")
            return key
    else:
        import select
        import termios
        import tty

        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        tty.setcbreak(fd)

        def restore():
            termios.tcsetattr(fd, termios.TCSADRAIN, old)

        def read():
            if not select.select([fd], [], [], 0)[0]:
                return ""
            key = os.read(fd, 1)
            if not key:
                return "q"
            if key == b"\x1b":
                for _ in range(2):
                    if select.select([fd], [], [], 0.02)[0]:
                        key += os.read(fd, 1)
                return {b"\x1b[A": "up", b"\x1b[B": "down"}.get(key, "other")
            return key.decode("ascii", "replace")

    try:
        print("\033[?1049h\033[?25l\033[2J", end="", flush=True)
        yield read
    finally:
        try:
            print("\033[0m\033[?25h\033[?1049l", end="", flush=True)
        finally:
            restore()


def live(args, ui, pool, read):
    events = SimpleQueue()
    report = {}
    future = None
    target = busy = ""
    hold = False
    last = None
    started = due = 0
    updates = []
    color = "NO_COLOR" not in os.environ
    while True:
        now = time.monotonic()
        key = read()
        if key == "\t":
            key = "tab"
        if key == "\x03":
            return 0
        finished = future is not None and future.done()
        while True:
            try:
                kind, value = events.get_nowait()
            except Empty:
                break
            if kind == "log":
                updates.append(value)
            else:
                busy = "Running " + value
        if finished:
            report = future.result()
            updates.extend(snapshot(args.repo, report))
            future = None
            busy = ""
            due = now + args.interval
        if not hold and future is None and (target or (now >= due and (not key or not report))):
            busy = "Preparing checks" if target else "Scanning"
            started = now
            future = pool.submit(update, args, target, report, events)
            target = ""
        size = shutil.get_terminal_size((100, 28))
        status = f"{busy}  {int(now - started)}s" if busy else ""
        if key or updates or last != (size, status):
            action, lines = draw(ui, size, key, status, args.allow_run, color, updates)
            updates.clear()
            last = (size, status)
            if action == "quit":
                if future and busy != "Scanning":
                    print("\033[H\033[2JFinishing confirmed checks before exit...", flush=True)
                    future.result()
                return 0
            if action == "refresh":
                due = 0
            if action.startswith("run ") and args.allow_run and hold and key == "y" and not future:
                target = action[4:]
            hold = action == "hold"
            print("\033[H" + "\033[K\r\n".join(lines) + "\033[K\033[J", end="", flush=True)
        time.sleep(0.05)


def execute(args):
    args.triage = diagnosis.session(args)
    if (
        not args.ui.is_absolute()
        or not args.ui.is_file()
        or (os.name == "nt" and args.ui.suffix.lower() != ".exe")
    ):
        raise ValueError("--ui requires an absolute path to a trusted somna-ui binary")
    args.repo = workspace.root(args.repo)
    with subprocess.Popen(
        [args.ui], stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf8"
    ) as ui:
        try:
            if args.once:
                report = update(args, "", {}, SimpleQueue())
                _, lines = draw(
                    ui,
                    shutil.get_terminal_size((100, 24)),
                    "2" if report.get("issues") and not report.get("plan_error") else "",
                    "",
                    False,
                    False,
                    snapshot(args.repo, report),
                )
                frame = "\n".join(s.rstrip() for s in lines)
                try:
                    print(frame)
                except UnicodeEncodeError:
                    print(frame.encode("ascii", "replace").decode("ascii"))
                return 2 if report.get("issues") or report.get("plan_error") else 0
            with ThreadPoolExecutor(max_workers=1) as pool, terminal() as read:
                return live(args, ui, pool, read)
        except KeyboardInterrupt:
            return 0
        finally:
            ui.terminate()
