"""Local OTLP receiver: stores Claude Code's native OpenTelemetry export as files.

Contract
  Input:  OTLP over HTTP with JSON bodies (OTEL_EXPORTER_OTLP_PROTOCOL=http/json), sent with
          Content-Length or chunked, plain or gzip,
          POST /v1/logs, /v1/metrics, /v1/traces on 127.0.0.1:4318.
  Output: one line per export request, the OTLP JSON body re-serialised compactly (same content,
          whitespace and escapes may differ), appended to
          <dir>/<signal>-<UTC date>.jsonl (signal: logs, metrics, traces).
          Same line format as the OpenTelemetry Collector's file exporter with
          format json, so a collector can replace this file without changing a reader.

It stores what Claude Code exports and nothing else: no parsing, no second log.
A protobuf body gets 415, so a wrong protocol setting shows in `claude --debug-file`
as a `[3P telemetry]` error instead of silently empty files.

Start:  python tools/run-log/receiver.py [--dir DIR] [--port 4318]
        Default DIR: <run-log dir>/otel, the folder runlog.py reads (RUN_LOG_DIR or ~/.claude/run-log).
        Refuses to start when the port is taken, so a second copy cannot sit there silently.
        Standard library only.
"""
import argparse
import gzip
import json
import os
import pathlib
import sys
import threading
import zlib
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from runlog import default_dir

SIGNALS = {"/v1/logs": "logs", "/v1/metrics": "metrics", "/v1/traces": "traces"}
_lock = threading.Lock()


class Server(ThreadingHTTPServer):
    # On Windows address reuse lets a second copy bind the same port; elsewhere it only allows a quick restart.
    allow_reuse_address = os.name != "nt"


def make_handler(out_dir: pathlib.Path):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            signal = SIGNALS.get(self.path.split("?")[0])
            if not signal:
                return self._reply(404, {"error": "unknown path"})
            if "json" not in (self.headers.get("Content-Type") or ""):
                return self._reply(415, {"error": "set OTEL_EXPORTER_OTLP_PROTOCOL=http/json"})
            try:
                body = self._body()
                line = json.dumps(json.loads(body), separators=(",", ":"))
            except (ValueError, OSError, EOFError, zlib.error):
                return self._reply(400, {"error": "body is not JSON"})
            day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            with _lock, open(out_dir / f"{signal}-{day}.jsonl", "a+b") as f:
                # a line cut off by an earlier stop is closed first, so this batch stays its own line
                lead = b""
                if f.seek(0, 2):
                    f.seek(-1, 2)
                    lead = b"" if f.read(1) == b"\n" else b"\n"
                f.write(lead + line.encode("utf-8") + b"\n")
            self._reply(200, {})

        def _body(self) -> bytes:
            """The request body, sent with Content-Length or chunked, gzip undone."""
            if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
                body = b""
                while True:
                    head = self.rfile.readline()
                    if not head:
                        raise EOFError("chunked body ended before its last chunk")
                    size = int(head.split(b";")[0].strip(), 16)
                    if size == 0:
                        while self.rfile.readline().strip():   # trailers up to the empty line
                            pass
                        break
                    body += self.rfile.read(size)
                    self.rfile.readline()
            else:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if (self.headers.get("Content-Encoding") or "").lower() == "gzip":
                body = gzip.decompress(body)
            return body

        def _reply(self, code, payload):
            data = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    return Handler


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=pathlib.Path, default=None)
    ap.add_argument("--port", type=int, default=4318)
    a = ap.parse_args()
    out = a.dir or default_dir() / "otel"
    out.mkdir(parents=True, exist_ok=True)
    try:
        server = Server(("127.0.0.1", a.port), make_handler(out))
    except OSError as e:
        sys.exit(f"run-log receiver: port {a.port} is taken ({e}); is it already running?")
    print(f"run-log receiver on 127.0.0.1:{a.port}, writing to {out}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
