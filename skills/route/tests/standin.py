"""Stand-in for the Codex and Claude command lines: replays output recorded from real calls (tests/recorded).

    python standin.py codex|claude <the arguments Route passes>

STANDIN_LOG     a file; every call appends its arguments as one JSON line
STANDIN_CASE    ok (default), empty, review, limit, other-model, no-usage, retry, update-fails
STANDIN_MCP     the JSON `mcp list --json` prints (default: one server on, one off)
STANDIN_VERSION the version this command line starts at (default 99.0.0); `update` moves it to 99.1.0
CODEX_HOME      where the Codex session file goes, as Codex itself writes it
"""
import json
import os
import sys
import uuid
from pathlib import Path

REC = Path(__file__).parent / "recorded"
REVIEW = """1. Criteria: met.\n\n```json\n{"criteria": [{"criterion": "c1", "met": true, "evidence": "test"}],
 "findings": [{"severity": "Note", "lens": "Blast Radius", "where": "a.py:1", "case": "a user runs it twice"}],
 "outside_scope": [], "not_checked": []}\n```"""


def opt(args, flag):
    return args[args.index(flag) + 1] if flag in args else None


def config(args, key):
    for i, a in enumerate(args):
        if a == "-c" and args[i + 1].startswith(key + "="):
            return args[i + 1].split("=", 1)[1].strip('"')
    return None


def codex(args, case):
    updated = Path(os.environ["CODEX_HOME"]) / "standin-updated"
    if args[:2] == ["debug", "models"]:
        models = json.loads((REC / "codex_models.json").read_text(encoding="utf-8"))
        if updated.is_file():       # a newer command line knows a newer model
            models["models"].insert(0, dict(models["models"][0], slug="gpt-6.3-astra"))
        print(json.dumps(models))
        return 0
    if "mcp" in args and "list" in args:    # the user's MCP servers, as `codex mcp list --json` prints them
        print(os.environ.get("STANDIN_MCP") or json.dumps([{"name": "docs", "enabled": True},
                                                           {"name": "old", "enabled": False}]))
        return 0
    if args[:1] == ["--version"]:       # a version no list anywhere knows
        print("codex-cli " + ("99.1.0" if updated.is_file() else os.environ.get("STANDIN_VERSION", "99.0.0")))
        return 0
    if args[:1] == ["update"]:
        if case == "update-fails":
            print("error: could not download the release", file=sys.stderr)
            return 1
        updated.parent.mkdir(parents=True, exist_ok=True)
        updated.write_text(os.environ.get("PATH", "").split(os.pathsep)[0], encoding="utf-8")   # the first folder searched
        return 0
    sys.stdin.read()
    thread = args[-2] if args[:2] == ["exec", "resume"] else str(uuid.uuid4())
    if case == "limit":
        msg = (REC / "openai_limit.txt").read_text(encoding="utf-8")
        print(json.dumps({"type": "thread.started", "thread_id": thread}))
        print(json.dumps({"type": "error", "message": msg}))
        print(json.dumps({"type": "turn.failed", "error": {"message": msg}}))
        return 1
    if case == "retry":
        print(json.dumps({"type": "error", "message": "Reconnecting... 1/5"}))
    for line in (REC / "codex_output.jsonl").read_text(encoding="utf-8").splitlines():
        ev = json.loads(line)
        if ev["type"] == "thread.started":
            ev["thread_id"] = thread
        if case == "empty" and ev.get("item", {}).get("type") == "agent_message":
            continue
        if case == "review" and ev.get("item", {}).get("type") == "agent_message":
            ev["item"]["text"] = REVIEW
        print(json.dumps(ev))
    session = []
    for line in (REC / "codex_session.jsonl").read_text(encoding="utf-8").splitlines():
        ev = json.loads(line)
        p = ev["payload"]
        if ev["type"] == "session_meta":
            p["cli_version"] = "99.1.2"
        if ev["type"] == "turn_context":
            p["model"] = "gpt-6.1-sol" if case == "other-model" else opt(args, "-m")
            p["effort"] = config(args, "model_reasoning_effort") or "low"
        if case == "no-usage" and p.get("type") == "token_count":
            continue
        session.append(json.dumps(ev))
    folder = Path(os.environ["CODEX_HOME"]) / "sessions" / "2026" / "12" / "01"
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / f"rollout-2026-12-01T00-00-00-{thread}.jsonl", "a", encoding="utf-8") as f:
        f.write("\n".join(session) + "\n")
    return 0


def claude(args, case):
    sys.stdin.read()
    for line in (REC / "claude_output.jsonl").read_text(encoding="utf-8").splitlines():
        ev = json.loads(line)
        if ev["type"] == "result":
            usage = next(iter(ev["modelUsage"].values()))
            ev["modelUsage"] = {opt(args, "--model"): usage}
            ev["session_id"] = opt(args, "--resume") or ev["session_id"]
        print(json.dumps(ev, ensure_ascii=False))
    return 0


def main():
    which, args = sys.argv[1], sys.argv[2:]
    if os.environ.get("STANDIN_LOG"):
        with open(os.environ["STANDIN_LOG"], "a", encoding="utf-8") as f:
            f.write(json.dumps([which] + args) + "\n")
    sys.stdout.reconfigure(encoding="utf-8")
    return (codex if which == "codex" else claude)(args, os.environ.get("STANDIN_CASE", "ok"))


if __name__ == "__main__":
    sys.exit(main())
