"""Run the user's argv once. Collected text is evidence, never a command."""

import ast
import hashlib
import os
import re
import shutil
import subprocess
import sys
from contextlib import redirect_stdout
from dataclasses import dataclass
from pathlib import Path
from threading import Thread

from .dependencies import Scan, local, read, scan_repo

LIMIT = 64 * 1024
FRAME = re.compile(r'File "([^"\n]{1,512})", line (\d{1,8})|^([^\r\n]{1,512}\.py):(\d{1,8}):', re.M)
ERROR = re.compile(r"^(?:E\s+)?(?:[\w.]+\.)?([A-Za-z_]\w{0,80}(?:Error|Exception))(?::|$)", re.M)
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def pump(pipe, destination, tail):
    with pipe:
        while chunk := pipe.read1(16384):
            tail.extend(chunk)
            del tail[:-LIMIT]
            if destination:
                try:
                    if hasattr(destination, "buffer"):
                        destination.buffer.write(chunk)
                    else:
                        destination.write(chunk.decode(errors="replace"))
                    destination.flush()
                except (OSError, ValueError):
                    destination = None


def capture(argv):
    tails = [bytearray(), bytearray()]
    child = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    threads = [
        Thread(target=pump, args=(pipe, stream, tail), daemon=True)
        for pipe, stream, tail in zip(
            (child.stdout, child.stderr), (sys.stdout, sys.stderr), tails, strict=True
        )
    ]
    for thread in threads:
        thread.start()
    try:
        code = child.wait()
    except KeyboardInterrupt:
        try:
            child.wait(timeout=1)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
        raise
    # A background descendant may still hold a pipe open. Readers own the pipes.
    for thread in threads:
        thread.join(timeout=1)
    log = "\n".join(t.decode("utf8", "replace") for t in tails)
    return code, ANSI.sub("", log.replace("\r\n", "\n"))


@dataclass(frozen=True)
class Failure:
    kind: str
    file: str = ""
    line: int = 0


def identify(root, log):
    errors = list(ERROR.finditer(log))
    kind = errors[-1][1] if errors else ""
    prefix = log[: errors[-1].start()] if errors else log
    for frame in reversed(list(FRAME.finditer(prefix))[-12:]):
        name = Path(frame[1] or frame[3])
        if name.is_absolute():
            if not name.is_relative_to(root):
                continue
            name = name.relative_to(root)
        if (
            name.suffix != ".py"
            or set(name.parts) & {".git", ".venv", "site-packages"}
            or not re.fullmatch(r"[\w./ -]{1,250}", name.as_posix())
        ):
            continue
        try:
            if local(root, name).is_file():
                return Failure(kind, name.as_posix(), int(frame[2] or frame[4]))
        except (ValueError, OSError):
            continue
    return Failure(kind)


def git_evidence(root, name):
    """Compare Git object IDs without checkout, filters, hooks or lazy fetches."""
    if not local(root, ".git").is_dir():
        return
    git = shutil.which("git")
    if not git or Path(git).resolve().is_relative_to(root):
        return
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")

    def oid(ref):
        result = subprocess.run(
            [git, "--no-replace-objects", "rev-parse", "--verify", f"{ref}:{name}"],
            cwd=root,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=2,
            check=False,
        )
        value = result.stdout.strip()
        return (
            value
            if result.returncode == 0 and re.fullmatch(rb"[0-9a-f]{40}|[0-9a-f]{64}", value)
            else None
        )

    try:
        head = oid("HEAD")
        if not head:
            return
        with local(root, name).open("rb") as f:
            raw = f.read(LIMIT + 1)
        if len(raw) > LIMIT:
            return
        digest = hashlib.sha1 if len(head) == 40 else hashlib.sha256

        def blob(data):
            return digest(b"blob %d\0" % len(data) + data).hexdigest().encode()

        if head not in (blob(raw), blob(raw.replace(b"\r\n", b"\n"))):
            print("Git: failing file differs from HEAD. Review the working copy.")
        elif (previous := oid("HEAD^")) and previous != head:
            print("Git: failing file changed in the latest commit. Review its diff.")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return


def inspect_frame(root, failure):
    if not failure.file:
        return False
    print(f"Project frame: {failure.file}:{failure.line}")
    git_evidence(root, failure.file)
    try:
        text = read(root, failure.file, LIMIT)
        if len(re.findall(r"[^\w\s]", text)) > 2000:
            return False
        tree = ast.parse(text)
    except SyntaxError as exc:
        if failure.kind in ("SyntaxError", "IndentationError") and exc.lineno == failure.line:
            print(
                "Confirmed parse error on this line. Check syntax and indentation before retrying."
            )
            return True
        return False
    except (ValueError, OSError, RecursionError):
        return False
    for node in ast.walk(tree):
        if getattr(node, "lineno", 0) != failure.line:
            continue
        if (
            failure.kind == "ZeroDivisionError"
            and isinstance(node, ast.BinOp)
            and isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod))
        ):
            print(
                "Division or remainder by zero. Validate the divisor and handle zero before this operation."
            )
            return True
        if failure.kind in ("KeyError", "IndexError") and isinstance(node, ast.Subscript):
            print(
                "Lookup failed. Check key presence or index bounds against the input before this access."
            )
            return True
        if (
            failure.kind == "FileNotFoundError"
            and isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "open"
        ):
            print(
                "File open failed. Verify the path against the working directory and required inputs."
            )
            return True
    return False


def diagnose(root, args, log, failure, database=None):
    from .bot import investigate

    print("\nSomna | command failed. Inspecting current evidence.")
    try:
        scan = scan_repo(root, args.dev)
    except (OSError, ValueError, AttributeError, TypeError, RecursionError, KeyError):
        scan = Scan(gaps=["environment unreadable"])
    for issue in scan.issues[:5]:
        print("Dependency:", issue)
    if scan.gaps:
        print("Dependency coverage incomplete:", scan.gaps[0])
    if not inspect_frame(root, failure):
        investigate(root, scan, args, log=log, database=database)


def run(root, args):
    from . import resolutions

    argv = args.run[1:]
    try:
        ticket = resolutions.begin(root, argv)
    except Exception:
        ticket = None
        print("Somna: retry memory unavailable.", file=sys.stderr)
    code, log = capture(argv)
    with redirect_stdout(sys.stderr):
        try:
            failure = identify(root, log) if code else None
        except (OSError, ValueError):
            failure = Failure("") if code else None
        if ticket:
            try:
                resolutions.finish(ticket, root, failure, log)
            except Exception:
                ticket = None
                print("Somna: retry evidence could not be recorded.")
        if code:
            try:
                diagnose(root, args, log, failure, None if ticket else Path(":memory:"))
            except Exception:
                # Diagnostic errors must never replace the child verdict.
                print("Somna: incomplete investigation. Check local evidence and permissions.")
    return code if code >= 0 else 128 - code
