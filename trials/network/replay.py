"""Replay a changed HTTP response without touching tracked inputs. Loopback only."""

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from somna import tasks
from somna.sources import git


class Service(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(self.server.body)

    def log_message(self, *args):
        pass


def trial(repo, state, server, setting, *, verify=False):
    repo.mkdir()
    git(repo, "init", "--template=", "--object-format=sha1", "-q", "-b", "main")
    (repo / "tests").mkdir()
    (repo / "tests/test_api.py").write_text(
        "import unittest,http.client\nclass Api(unittest.TestCase):\n def test_value(self):\n"
        f"  c=http.client.HTTPConnection('127.0.0.1',{server.server_port},timeout=3)\n"
        "  c.request('GET','/')\n  self.assertEqual(c.getresponse().read(),b'ok')\n"
    )
    (repo / "somna.toml").write_text(
        '[responsibilities.api]\nrunner="unittest"\ntargets=["tests"]\n' + setting + "\n"
    )
    server.body = b"ok"
    first = tasks.run_one(repo, state, "api")
    server.body = b"changed"
    second = tasks.run_one(repo, state, "api")
    forced = tasks.run_one(repo, state, "api", force=True)
    if (
        first["status"] != "passed"
        or not forced["ran"]
        or forced["status"] != "failed"
        or "changed" not in forced["output"]
    ):
        raise RuntimeError("inconclusive trial. Verify local HTTP access and the test runner")
    if (
        verify
        and setting
        and (not second["ran"] or second["status"] != "failed" or "changed" not in second["output"])
    ):
        raise RuntimeError(f"{setting} missed the changed HTTP response")
    return dict(
        setting=setting or "default",
        ran=second["ran"],
        second=second["status"],
        forced=forced["status"],
        false_pass=second["status"] == "passed",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify", action="store_true", help="require all protected modes to catch the change"
    )
    args = parser.parse_args()
    with (
        TemporaryDirectory() as directory,
        ThreadingHTTPServer(("127.0.0.1", 0), Service) as server,
    ):
        base = Path(directory).resolve()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for i, setting in enumerate(
                ("", "trace_reads=true", 'network="detect"', 'network="live"')
            ):
                row = trial(base / str(i), base / "state", server, setting, verify=args.verify)
                print(json.dumps(row))
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
