"""Claude Code PreToolUse hook: a session reaches another model only through route.

It refuses a shell command that starts the Codex or the Claude command line directly. Through route every
run leaves a record and names its model; a direct Codex call would silently take the default model of the
Codex configuration, and a headless Claude start runs a model outside every record. route starts the
command lines itself, not through the Bash or PowerShell tool, so this hook never sees route's own calls,
and it never touches anyone's own use of Codex or Claude outside Claude Code.

Install (user settings, PreToolUse, matcher "Bash|PowerShell"), with this file's own absolute path:
    python <folder of this file>/guard_hook.py
"""
import json
import re
import sys
from pathlib import Path

CODEX = re.compile(
    r"""(?ix)
    (?:^|[\s;&|("'/\\])            # start of a command or a path separator
    codex(?:\.exe)?["']?
        (?:\s+-[^\s]+(?:\s+[^\s-][^\s]*)?)*        # only flags (and one value each) may come first
        \s+(?:exec|e|review|resume|fork|cloud|app-server|mcp-server|apply|a|sandbox)\b   # subcommands that reach a model or a sandbox (N11)
    """)
# Claude in print mode, wherever it stands in the command.
CLAUDE_PRINT = re.compile(r"""(?ix)(?:^|[\s;&|("'/\\])claude(?:\.exe)?["']?\s+(?:[^\n;&|]*\s)?(?:-p|--print)\b""")
# Claude started as a command at all: at the start of a command (after ; & | ( or a line break), after
# environment assignments such as BUN_BE_BUN=1, PowerShell's call operator & or a path. Issue 118.
# Lower case only, and not followed by = or : (prose and assignments that begin with the word pass).
CLAUDE_START = re.compile(
    r"""(?x)
    (?:^|[;&|(\n])[ \t]*
    (?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*            # VAR=value prefixes
    (?:&\s*)?                                     # PowerShell's call operator
    (?:["'][^"'\n]*[/\\]|["']?(?:[^\s"';&|()]*[/\\])?)   # an optional path to it, quoted or not
    claude(?:\.exe|\.EXE)?["']?
    (?=\s|$|[;&|)])(?!\s*[=:])
    (?P<rest>[^\n;&|)]*)
    """)
HARMLESS = re.compile(r"(?i)^\s*(?:--version|-v|--help|-h)\s*$")   # reports and starts nothing
# route's own Codex login (ACL tier 1 keeps other accounts out, not processes running as the user; D6).
ROUTE_HOME = re.compile(r"(?i)route[\\/]+codex-home")
ROUTE = (Path(__file__).resolve().parent / "route.py").as_posix()


# Text that is data, not commands: heredoc bodies and single-quoted strings (commit messages, patterns).
HEREDOC = re.compile(r"""<<-?[ \t]*(['"]?)([A-Za-z_]\w*)\1[^\n]*\n.*?\n[ \t]*\2[ \t]*(?=\n|$)""", re.S)
SINGLE = re.compile(r"'[^']*'")
QUOTED_START = re.compile(r"(?:^|[/\\])claude(?:\.exe|\.EXE)?$")    # a quoted path to the program stays


def data(m: re.Match) -> str:
    return m.group(0) if QUOTED_START.search(m.group(0)[1:-1]) else "''"


def starts_claude(command: str) -> bool:
    if CLAUDE_PRINT.search(command):
        return True
    command = SINGLE.sub(data, HEREDOC.sub("", command))
    return any(not HARMLESS.match(m.group("rest")) for m in CLAUDE_START.finditer(command))


def decide(payload: dict) -> dict | None:
    """Defence in depth only: a text match can be spelled around (red team N11). The boundaries are the
    sandbox, the flow rules and route's own approval dialog."""
    if payload.get("tool_name") not in ("Bash", "PowerShell"):
        return None
    command = payload.get("tool_input", {}).get("command", "")
    if not (CODEX.search(command) or starts_claude(command) or ROUTE_HOME.search(command)):
        return None
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            "route guard: other models are reached only through route, so that every run is recorded and "
            f"names its model: python -I {ROUTE} send --model NAME (or --role ROLE) --brief FILE. "
            "See route's SKILL.md."),
    }}


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    decision = decide(payload)
    if decision:
        print(json.dumps(decision))
    return 0


if __name__ == "__main__":
    sys.exit(main())
