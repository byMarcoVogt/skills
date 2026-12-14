"""Run Log helper: adds to Claude Code's native OpenTelemetry export what it cannot know.

Contract
  mark   Input:  --session-id (Claude Code's session.id), --work-item (owner/repo#N or plans/<file>),
                 --stage, --outcome, --retries (default 0), --commit (optional, the commit the stage left).
         Output: one JSON line appended to <dir>/marks.jsonl:
                 {"time_unix_nano": "...", "attributes": {"session.id": ..., "work_item.id": ...,
                  "work_item.stage": ..., "work_item.outcome": ..., "work_item.retries": N,
                  "vcs.ref.head.revision": ... only with --commit}}
  query  Input:  the receiver's files <dir>/otel/logs-*.jsonl (OTLP JSON, see receiver.py) and marks.jsonl.
         Output: one row per mark: work_item.id, work_item.stage, model, input/output/cache tokens,
                 cost_usd, duration_s, work_item.outcome, work_item.retries, session.id,
                 and vcs.ref.head.revision when marked
                 (--format jsonl, default, or table). --all adds sessions without a mark.

What it adds is only work item, stage, outcome and retries. Model, tokens, cost and time come from
the export's claude_code.api_request events, read as they are; nothing is collected twice and no
transcript is read. Names follow OpenTelemetry: session.id is Claude Code's own attribute,
vcs.ref.head.revision is the semantic convention for a commit, the four added ones share the
namespace work_item (OpenTelemetry has no convention for a work item). Each row points to its raw
data by session and commit; nothing is copied or prepared ahead.

One session is one stage of one work item. Start it with `claude --session-id <uuid>` or read
session_id from `--output-format json`, then mark it when the stage ends. A second mark of the
same session and stage replaces the first (a corrected outcome). Marks of different stages on one
session share its numbers; query flags them with "shared_session": true. A marked session with no
api_request in the export gets "export_missing": true (telemetry off for that run, or its batch
not yet sent). In an interactive session /clear starts a new session.id.

Default <dir>: ~/.claude/run-log (override with --dir or RUN_LOG_DIR). Standard library only.
"""
import argparse
import json
import os
import pathlib
import sys
import time
from collections import defaultdict

STAGES = ("triage", "plan", "build", "review", "qa", "merge")
OUTCOMES = ("done", "merged", "parked", "failed", "closed")
TOKENS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_creation_tokens")


def default_dir() -> pathlib.Path:
    return pathlib.Path(os.environ.get("RUN_LOG_DIR") or pathlib.Path.home() / ".claude" / "run-log")


def _value(v: dict):
    """An OTLP JSON AnyValue as a plain Python value."""
    for k in ("stringValue", "boolValue", "doubleValue"):
        if k in v:
            return v[k]
    if "intValue" in v:
        return int(v["intValue"])
    return None


def _attrs(items) -> dict:
    return {a["key"]: _value(a.get("value", {})) for a in items or []}


def _lines(path: pathlib.Path):
    """Parsed JSON lines; a line cut off (receiver stopped mid-write) is skipped with a warning."""
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                yield json.loads(line)
            except ValueError:
                print(f"runlog: skipped unreadable line {n} of {path}", file=sys.stderr)


def _num(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def api_requests(otel_dir: pathlib.Path):
    """Yield (time_ns, attributes) for each claude_code.api_request log record in the export."""
    for path in sorted(otel_dir.glob("logs-*.jsonl")):
        for doc in _lines(path):
            for rl in doc.get("resourceLogs", []):
                resource = _attrs(rl.get("resource", {}).get("attributes"))
                for sl in rl.get("scopeLogs", []):
                    for rec in sl.get("logRecords", []):
                        a = {**resource, **_attrs(rec.get("attributes"))}
                        name = rec.get("eventName") or a.get("event.name") or _value(rec.get("body", {}))
                        if name in ("api_request", "claude_code.api_request"):
                            t = int(rec.get("timeUnixNano") or 0) or int(rec.get("observedTimeUnixNano") or 0)
                            yield t, a


def sessions(otel_dir: pathlib.Path) -> dict:
    out = defaultdict(lambda: {"models": set(), "cost_usd": 0.0, "t0": None, "t1": None,
                               "api_ms": 0.0, **{k: 0 for k in TOKENS}})
    for t, a in api_requests(otel_dir):
        s = out[a.get("session.id")]
        if a.get("model"):
            s["models"].add(a["model"])
        for k in TOKENS:
            s[k] += int(_num(a.get(k)))
        s["cost_usd"] += _num(a.get("cost_usd"))
        ms = _num(a.get("duration_ms"))
        s["api_ms"] += ms
        start = t - int(ms * 1e6)
        s["t0"] = start if s["t0"] is None else min(s["t0"], start)
        s["t1"] = t if s["t1"] is None else max(s["t1"], t)
    return out


def read_marks(path: pathlib.Path) -> list:
    if not path.exists():
        return []
    latest = {}
    for doc in _lines(path):
        a = doc.get("attributes", {})
        latest.pop((a.get("session.id"), a.get("work_item.stage")), None)
        latest[(a.get("session.id"), a.get("work_item.stage"))] = a
    return list(latest.values())


def row(mark: dict, s: dict | None, shared: bool) -> dict:
    missing = s is None
    s = s or {"models": set(), "cost_usd": 0.0, "t0": None, "t1": None, **{k: 0 for k in TOKENS}}
    r = {"work_item.id": mark.get("work_item.id"), "work_item.stage": mark.get("work_item.stage"),
         "model": ",".join(sorted(s["models"])) or None, **{k: s[k] for k in TOKENS},
         "cost_usd": round(s["cost_usd"], 6),
         "duration_s": round((s["t1"] - s["t0"]) / 1e9, 3) if s["t0"] is not None else None,
         "work_item.outcome": mark.get("work_item.outcome"),
         "work_item.retries": mark.get("work_item.retries"), "session.id": mark.get("session.id")}
    if mark.get("vcs.ref.head.revision"):
        r["vcs.ref.head.revision"] = mark["vcs.ref.head.revision"]
    if shared:
        r["shared_session"] = True
    if missing:
        r["export_missing"] = True
    return r


def query(d: pathlib.Path, include_all: bool) -> list:
    data, marks = sessions(d / "otel"), read_marks(d / "marks.jsonl")
    per_session = defaultdict(int)
    for m in marks:
        per_session[m.get("session.id")] += 1
    rows = [row(m, data.get(m.get("session.id")), per_session[m.get("session.id")] > 1) for m in marks]
    if include_all:
        rows += [row({"session.id": sid}, s, False) for sid, s in data.items() if sid not in per_session]
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=pathlib.Path, default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mark", help="record work item, stage, outcome and retries of one session")
    m.add_argument("--session-id", required=True)
    m.add_argument("--work-item", required=True)
    m.add_argument("--stage", required=True, choices=STAGES)
    m.add_argument("--outcome", required=True, choices=OUTCOMES)
    m.add_argument("--retries", type=int, default=0)
    m.add_argument("--commit", help="full commit id the stage left, if any")
    q = sub.add_parser("query", help="one row per marked session and stage, joined with the native export")
    q.add_argument("--all", action="store_true", help="also sessions without a mark")
    q.add_argument("--format", choices=("jsonl", "table"), default="jsonl")
    a = ap.parse_args(argv)
    d = a.dir or default_dir()

    if a.cmd == "mark":
        if a.retries < 0:
            ap.error("--retries must be 0 or more")
        if not a.session_id.strip() or not a.work_item.strip():
            ap.error("--session-id and --work-item must not be empty")
        d.mkdir(parents=True, exist_ok=True)
        rec = {"time_unix_nano": str(time.time_ns()), "attributes": {
            "session.id": a.session_id, "work_item.id": a.work_item, "work_item.stage": a.stage,
            "work_item.outcome": a.outcome, "work_item.retries": a.retries}}
        if a.commit:
            rec["attributes"]["vcs.ref.head.revision"] = a.commit
        with open(d / "marks.jsonl", "a+b") as f:
            lead = b""
            if f.seek(0, 2):   # a line cut off earlier is closed first, so this mark stays its own line
                f.seek(-1, 2)
                lead = b"" if f.read(1) == b"\n" else b"\n"
            f.write(lead + json.dumps(rec).encode("utf-8") + b"\n")
        return 0

    if not any((d / "otel").glob("logs-*.jsonl")):
        print(f"runlog: no export in {d / 'otel'} yet (receiver not running, or telemetry off)", file=sys.stderr)
    rows = query(d, a.all)
    if a.format == "jsonl":
        for r in rows:
            print(json.dumps(r))
    else:
        cols = ("work_item.id", "work_item.stage", "model", "input_tokens", "output_tokens",
                "duration_s", "work_item.outcome", "work_item.retries", "session.id")
        def cell(r, c):
            if c == "model" and r.get("export_missing"):
                return "(no export)"
            if c == "work_item.stage" and r.get("shared_session"):
                return f"{r[c]} (shared session)"
            return "" if r.get(c) is None else str(r.get(c))
        table = [cols] + [tuple(cell(r, c) for c in cols) for r in rows]
        widths = [max(len(t[i]) for t in table) for i in range(len(cols))]
        for t in table:
            print("  ".join(v.ljust(w) for v, w in zip(t, widths)).rstrip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
