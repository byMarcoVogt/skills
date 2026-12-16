"""Claude Code PreToolUse hook: a session reaches another model only through route.

It refuses a shell command that starts the Codex or the Claude command line directly. Through route every
run leaves a record and names its model; a direct Codex call would silently take the default model of the
Codex configuration, and a headless Claude start runs a model outside every record. route starts the
command lines itself, not through the Bash or PowerShell tool, so this hook never sees route's own calls,
and it never touches anyone's own use of Codex or Claude outside Claude Code.

Spike exception (issue 119): a headless Claude run passes when the hook's own environment names a spike folder in
ROUTE_GUARD_SPIKE_DIR and the run's folder lies under it. The run's folder is the target of one leading cd,
Set-Location, pushd or Push-Location, or else the hook's cwd; it must exist, and links are resolved. Only a
run in print mode passes. The rest of the command may change no folder and may not widen the run (--add-dir,
--dangerously-skip-permissions, bypassPermissions). Codex and route's Codex home stay refused everywhere. Only
the owner sets the variable, and removes it when the spike is done.

Install (user settings, PreToolUse, matcher "Bash|PowerShell"), with this file's own absolute path:
    python <folder of this file>/guard_hook.py
"""
import json
import os
import posixpath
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


SPIKE_ENV = "ROUTE_GUARD_SPIKE_DIR"
# One leading change of folder, then && or ;. The target quoted or plain.
LEADING_CD = re.compile(r"""(?ix)^\s*(?:cd|set-location|sl|pushd|push-location)\s+(?:-(?:literal)?path\s+)?
    (?:"(?P<dq>[^"\n]*)"|'(?P<sq>[^'\n]*)'|(?P<bare>[^\s;&|"'()]+))\s*(?:&&|;)""")
ANY_CD = re.compile(r"(?i)(?:^|[;&|(\n`]|\$\()\s*(?:cd|chdir|set-location|sl|pushd|push-location|popd|pop-location)\b")
WIDENS = re.compile(r"(?i)--add-dir|--dangerously-skip-permissions|bypasspermissions")
ABSOLUTE = re.compile(r"^(?:/|[a-z]:/)")


def folder(path: str) -> str:
    """One spelling for a folder: forward slashes, Git Bash's /c/ as c:/, no .., links resolved, lower case."""
    p = path.strip().replace("\\", "/")
    p = re.sub(r"^/([a-zA-Z])(?=/|$)", r"\1:", p)
    p = posixpath.normpath(p)
    if os.path.isdir(p):
        p = os.path.realpath(p).replace("\\", "/")   # a junction or link inside the spike leads where it leads
    return p.lower()


def spike_run(payload: dict, command: str) -> bool:
    """True when the command runs inside the spike folder the hook's own environment names."""
    root = folder(os.environ.get(SPIKE_ENV, "")) if os.environ.get(SPIKE_ENV, "").strip() else ""
    if not ABSOLUTE.match(root + "/") or len([part for part in root.split("/") if part]) < 2:
        return False                                  # unset, relative, or a whole drive
    if WIDENS.search(command) or not CLAUDE_PRINT.search(command):
        return False
    cwd = payload.get("cwd") or ""
    m = LEADING_CD.match(command)
    if ANY_CD.search(command[m.end():] if m else command):
        return False
    if m:
        target = m.group("dq") if m.group("dq") is not None else m.group("sq") or m.group("bare")
        if not target or re.search(r"[~$`%]", target):
            return False                              # home, variables and expansions are not read
        where = target if ABSOLUTE.match(folder(target) + "/") else (cwd and cwd + "/" + target)
    else:
        where = cwd
    if not where:
        return False
    where = folder(where)
    if not os.path.isdir(where):
        return False                                  # a failed cd would leave the run where it started
    return where == root or where.startswith(root + "/")


def decide(payload: dict) -> dict | None:
    """Defence in depth only: a text match can be spelled around (red team N11). The boundaries are the
    sandbox, the flow rules and route's own approval dialog."""
    if payload.get("tool_name") not in ("Bash", "PowerShell"):
        return None
    command = payload.get("tool_input", {}).get("command", "")
    refused = CODEX.search(command) or ROUTE_HOME.search(command) or (
        starts_claude(command) and not spike_run(payload, command))
    if not refused:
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
