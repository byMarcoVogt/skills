"""The helper's contract case: from tools/run-log, python -m unittest test_runlog

case/ holds synthetic data only, shaped like Claude Code's documented OTLP JSON export
(claude_code.api_request log records) plus two marks. case/expected.jsonl is the query's
expected output, checked by hand: build session 2500 input tokens, 10.0 s; review 1.0 s;
the unmarked third session appears only with --all.
"""
import contextlib
import gzip
import io
import json
import pathlib
import shutil
import socket
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

import receiver
import runlog

HERE = pathlib.Path(__file__).parent
CASE = HERE / "case"


def run(*argv) -> str:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        runlog.main(list(argv))
    return out.getvalue()


class ContractCase(unittest.TestCase):
    def test_query_matches_expected(self):
        self.assertEqual(run("--dir", str(CASE), "query"), (CASE / "expected.jsonl").read_text(encoding="utf-8"))

    def test_all_adds_unmarked_session(self):
        rows = [json.loads(l) for l in run("--dir", str(CASE), "query", "--all").splitlines()]
        self.assertEqual(len(rows), 3)
        self.assertIsNone(rows[2]["work_item.id"])

    def test_receiver_stores_what_query_reads(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        try:
            (tmp / "otel").mkdir()
            srv = ThreadingHTTPServer(("127.0.0.1", 0), receiver.make_handler(tmp / "otel"))
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{srv.server_address[1]}/v1/logs"
            lines = (CASE / "otel" / "logs-2026-12-14.jsonl").read_text(encoding="utf-8").splitlines()
            req = urllib.request.Request(url, lines[0].encode(), {"Content-Type": "application/json"})
            self.assertEqual(urllib.request.urlopen(req).status, 200)
            # the second batch chunked and gzipped, as a Node or Bun exporter may send it
            data = gzip.compress(lines[1].encode())
            with socket.create_connection(srv.server_address, timeout=10) as c:
                c.sendall(b"POST /v1/logs HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n"
                          b"Content-Encoding: gzip\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n"
                          + b"".join(b"%x\r\n%s\r\n" % (len(p), p) for p in (data[:10], data[10:]))
                          + b"0\r\n\r\n")
                reply = b""
                while chunk := c.recv(1024):
                    reply += chunk
                self.assertTrue(reply.startswith(b"HTTP/1.0 200") or reply.startswith(b"HTTP/1.1 200"), reply)
            srv.shutdown()
            srv.server_close()
            shutil.copy(CASE / "marks.jsonl", tmp / "marks.jsonl")
            self.assertEqual(run("--dir", str(tmp), "query"), (CASE / "expected.jsonl").read_text(encoding="utf-8"))
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
