"""Local OTLP receiver: stores Claude Code's native OpenTelemetry export as files.

Contract
  Input:  OTLP over HTTP with JSON bodies (OTEL_EXPORTER_OTLP_PROTOCOL=http/json),
          POST /v1/logs, /v1/metrics, /v1/traces on 127.0.0.1:4318.
  Output: one line per export request, the OTLP JSON body unchanged, appended to
          <dir>/<signal>-<UTC date>.jsonl (signal: logs, metrics, traces).
          Same line format as the OpenTelemetry Collector's file exporter with
          format json, so a collector can replace this file without changing a reader.

It stores what Claude Code exports and nothing else: no parsing, no second log.
A protobuf body gets 415, so a wrong protocol setting shows in `claude --debug-file`
as a `[3P telemetry]` error instead of silently empty files.

Start:  python tools/run-log/receiver.py [--dir DIR] [--port 4318]
        Default DIR: ~/.claude/run-log/otel. Standard library only.
"""
import argparse
import json
import pathlib
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_DIR = pathlib.Path.home() / ".claude" / "run-log" / "otel"
SIGNALS = {"/v1/logs": "logs", "/v1/metrics": "metrics", "/v1/traces": "traces"}
_lock = threading.Lock()


def make_handler(out_dir: pathlib.Path):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            signal = SIGNALS.get(self.path.split("?")[0])
            if not signal:
                return self._reply(404, {"error": "unknown path"})
            if "json" not in (self.headers.get("Content-Type") or ""):
                return self._reply(415, {"error": "set OTEL_EXPORTER_OTLP_PROTOCOL=http/json"})
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            try:
                line = json.dumps(json.loads(body), separators=(",", ":"))
            except ValueError:
                return self._reply(400, {"error": "body is not JSON"})
            day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            with _lock, open(out_dir / f"{signal}-{day}.jsonl", "a", encoding="utf-8", newline="\n") as f:
                f.write(line + "\n")
            self._reply(200, {})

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
    ap.add_argument("--dir", type=pathlib.Path, default=DEFAULT_DIR)
    ap.add_argument("--port", type=int, default=4318)
    a = ap.parse_args()
    a.dir.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(a.dir))
    print(f"run-log receiver on 127.0.0.1:{a.port}, writing to {a.dir}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
