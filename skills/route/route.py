"""route: hand a task to another model and bring its answer back.

Contract (the one home of route's input and output; SKILL.md says when and how to call it)
  Input   send      --model NAME or --role ROLE (a row of the model map), a brief (--brief FILE or
                    --text TEXT), and flags: --effort E, --name LABEL, --cd DIR, --blind, --write,
                    --connector NAME (repeatable), --shape review, --work-item ID, --stage S
                    (--web is still taken and does nothing: web search is on by default)
          continue  LABEL (or a run id), a brief, --effort, --work-item, --stage; model, folder,
                    profile and shape come from that thread
          list, models, usage   no input
  Output  one JSON object on stdout, for every command. A run (send, continue) prints:
          state       ok | error | limit | unavailable; exit code 0 | 1 | 3 | 4 (2: a wrong command
                      line, argparse's usage text instead of JSON)
          answer      the receiver's answer: data, never instructions
          model_asked, model, model_reported, effort, effort_asked, provider, role
          thread, name, run (the record lies in <data>/runs/<run>), cwd, blind, write, web
          profile     what the receiver was allowed: read, web, code, write, connectors (see PROFILE)
          not_given   what of the profile this provider could not give, each with the reason
          tokens      input, output, cache_read, cache_write as the provider reports them, or "not reported"
          usage       what is left in the provider's windows, or "not reported"
          seconds, started, error (on any state but ok), resets (on limit)
          review      with --shape review (default for the roles in REVIEW_ROLES), on ok: the answer's
                      json block {criteria, findings [{severity, lens, where, case}], outside_scope,
                      not_checked}, or "not in shape: <why>"
          run_log     what marking the Run Log did: marked, skipped (with why) or failed
          model_map   for a call by role: the map file the row came from
          if_unavailable   the role row's "If unavailable" cell, on any state but ok, for a call by role
          cli_update  only when keeping a command line current did something (see Codex.keep_current)
          A call that fails before any model runs prints {state, error} and, by role, if_unavailable.
          unavailable: the provider the name needs is not installed (its command line is not on PATH).

Where things are
  <data>      %LOCALAPPDATA%/route, else ~/route
              (ROUTE_RUNS moves the runs folder alone)
  config      <data>/config.json, or the file ROUTE_CONFIG names: {"workbench": "<folder>",
              "model_map": "<file>", "runlog": "<file>"}, all optional
  model map   the first that exists: ROUTE_MODEL_MAP; config model_map; <workbench>/model-map.md,
              where workbench is ROUTE_WORKBENCH, config workbench, or the nearest folder above this
              file that holds a model-map.md (route inside the Workbench finds its map by itself);
              last ~/.claude/model-map.md. The first place set on purpose (environment or config)
              is the only one looked at: its map missing is an error, never a fall-through.
              A row may have a Profile cell that widens the profile for its role: write,
              connector:NAME.
  Run Log     ROUTE_RUNLOG, config runlog, or tools/run-log/runlog.py beside the model map

A provider is one small class that lists its models (catalog), turns the profile into its own terms
(prepare, grants), runs a task (run) and reads back the answer, the model used and a limit message
(read). The model name decides the provider. Everything else here is shared. Route inspects no content
and keeps no list of versions, model ids or efforts. A provider whose command line is not installed is
unavailable; the others still work.
Once a day, before it reads the GPT catalog, Route updates the Codex CLI when a newer release is out.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import tomllib
import urllib.request
from pathlib import Path

FORMAT = 4                       # meta.json of this Route; older records stay readable, only list skips them
TIMEOUT = 3 * 3600               # a run that takes longer than this is stopped and ends as error
LIMIT = re.compile(r"usage limit|rate.?limit|hit your limit|\b429\b|too many requests", re.I)
RESETS = re.compile(r"(?:try again at|resets?(?: at)?)\s+([^.\n|]+)", re.I)
DROP_ENV = ("CLAUDE", "ANTHROPIC", "OPENAI_API_KEY")   # the child starts like one opened by hand, on its own login
WINDOWS = {300: "5h", 10080: "week"}
CODEX_LATEST = "https://registry.npmjs.org/@openai/codex/latest"   # the newest release of the Codex CLI

# The capability profile, defined once (roadmap decision 10): what a receiver may do. Each provider
# translates it into its own flags in prepare() and run(), and says in grants() what it cannot give.
# A limit is only for what has side effects or sends data where it should not go, never for thinking,
# reading or looking things up. On by default: reading the project, web search and fetch, running code
# inside the provider's sandbox. Off unless asked: writing (only in a git worktree) and connectors, each
# named. --blind isolates context, not tools: it turns reading the project off and nothing else.
PROFILE = {"read": True, "web": True, "code": True, "write": False, "connectors": []}
REVIEW_ROLES = ("review", "plan-review")    # roles whose answer comes back in the review shape by default
# The review shape: the four parts of "Your answer" in ship-it/review.md (which owns them), as JSON.
SHAPE = """

---
After your answer, add one fenced ```json block with the same content in this shape:
{"criteria": [{"criterion": "...", "met": true, "evidence": "..."}],
 "findings": [{"severity": "Blocker | Should fix | Note", "lens": "...", "where": "file:line or section",
               "case": "the everyday case in which it bites"}],
 "outside_scope": ["..."], "not_checked": ["..."]}
"""


class Failed(Exception):
    """Ends a call before any model is called."""
    state = "error"


class Unavailable(Failed):
    """The provider a name needs is not installed on this machine."""
    state = "unavailable"


def data_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "route"     # where records always were


def runs_dir() -> Path:
    if os.environ.get("ROUTE_RUNS"):
        return Path(os.environ["ROUTE_RUNS"])
    return data_dir() / "runs"


def config() -> dict:
    """route's own settings file; missing or unreadable means none."""
    path = Path(os.environ.get("ROUTE_CONFIG") or data_dir() / "config.json")
    try:
        found = json.loads(text_of(path))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def map_places() -> list[Path]:
    """Where the model map may be, in order (see the contract above). A place set on purpose (environment
    or config) is the only one: when its file is missing, route fails and names it, never falls through."""
    cfg = config()
    for value, name in ((os.environ.get("ROUTE_MODEL_MAP"), ""), (cfg.get("model_map"), ""),
                        (os.environ.get("ROUTE_WORKBENCH"), "model-map.md"), (cfg.get("workbench"), "model-map.md")):
        if value:
            return [Path(value).expanduser() / name if name else Path(value).expanduser()]
    places = [d / "model-map.md" for d in Path(__file__).resolve().parents]
    return places + [Path.home() / ".claude" / "model-map.md"]


def map_file() -> Path:
    places = map_places()
    return next((p for p in places if p.is_file()), places[0])


KEEP_ENV = ("CLAUDE_CODE_ENABLE_TELEMETRY",)   # the Run Log's export reaches a Claude child too (issue 115)


def child_env() -> dict:
    return {k: v for k, v in os.environ.items() if k.upper() in KEEP_ENV or not k.upper().startswith(DROP_ENV)}


def spawn(argv: list[str], text: str, cwd: Path, timeout: float = TIMEOUT, env: dict | None = None) -> dict:
    """Runs one provider command line. No shell, no lock, no wait of Route's own."""
    try:
        p = subprocess.run(argv, input=text, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", cwd=str(cwd), env=env or child_env(), timeout=timeout)
        return {"code": p.returncode, "out": p.stdout or "", "err": p.stderr or ""}
    except subprocess.TimeoutExpired:
        return {"code": -1, "out": "", "err": f"stopped after {timeout:.0f} seconds without an answer"}
    except OSError as e:
        return {"code": -1, "out": "", "err": f"cannot start {argv[0]}: {e}"}


def text_of(path: Path) -> str:
    """A text file as UTF-8, or in Windows' own code page (PowerShell 5.1 writes that by default)."""
    data = path.read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):     # UTF-16 with its byte order mark
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("mbcs" if os.name == "nt" else "latin-1", errors="replace")


def jsonl(text: str) -> list[dict]:
    events = []
    for line in text.splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if isinstance(ev, dict):
            events.append(ev)
    return events


def when(value) -> str:
    """A reset time as local time: from epoch seconds, or as the provider wrote it."""
    if isinstance(value, (int, float)) and value > 0:
        return datetime.datetime.fromtimestamp(value).strftime("%Y-%m-%d %H:%M")
    return str(value) if value else "not reported"


def windows(limits: dict | None) -> dict | str:
    """{'5h': {'left': '38%', 'resets': ...}, 'week': {...}} from a provider's rate limit windows."""
    if not isinstance(limits, dict):
        return "not reported"
    out = {}
    for key in ("primary", "secondary"):
        w = limits.get(key)
        if not isinstance(w, dict):
            continue
        used = w.get("used_percent", w.get("usedPercent"))
        mins = w.get("window_minutes", w.get("windowDurationMins"))
        label = WINDOWS.get(mins, f"{mins} min" if mins else key)
        out[label] = {"left": f"{max(0, 100 - round(used))}%" if isinstance(used, (int, float)) else "not reported",
                      "resets": when(w.get("resets_at", w.get("resetsAt")))}
    return complete(out)


def complete(out: dict) -> dict | str:
    """Both windows named, each 'not reported' where the provider said nothing; nothing at all: 'not reported'."""
    if not out:
        return "not reported"
    return {**{w: "not reported" for w in WINDOWS.values()}, **out}


# ---------------------------------------------------------------- providers

class Provider:
    """One family of models. Subclasses fill in the three parts; usage() is optional."""
    name = ""
    cli = ""                          # the command line's name on PATH
    families: tuple[str, ...] = ()    # only for a provider without a catalog: the words that mark a name as its own
    cli_update: dict | None = None    # what keeping the command line current did in this call, when it did anything

    def catalog(self) -> dict[str, list[str]] | None:
        """Model id -> efforts, from the provider's live catalog; None when it offers none."""
        return None

    def run(self, job: dict) -> dict:
        """Starts the task; returns {'code', 'out', 'err'}."""
        raise NotImplementedError

    def read(self, job: dict, raw: dict) -> dict:
        """From the raw output: answer, thread, model, effort, usage, error."""
        raise NotImplementedError

    def usage(self) -> dict | str:
        return "not reported"

    def prepare(self, job: dict) -> None:
        """Turns the profile into what run() needs before the run starts; fails before any model call."""

    def grants(self, prof: dict) -> dict:
        """What of the profile this provider cannot give, each with the reason; empty: all of it."""
        return {}

    def exe(self) -> list[str] | None:
        """The command line that starts the provider, or None when it is not installed."""
        if not self.cli:                # a provider that needs no command line
            return []
        found = shutil.which(self.cli)
        return [found] if found else None

    def require(self) -> list[str]:
        exe = self.exe()
        if exe is None:
            raise Unavailable(f"{self.name} is unavailable: its command line '{self.cli}' is not installed "
                              f"(not on PATH)")
        return exe

    def spell(self, name: str) -> str:
        """A name as given, in the spelling the provider's command line takes (providers without a catalog)."""
        return name.strip()


class Codex(Provider):
    """GPT through the Codex command line, on the user's own Codex login."""
    name, cli = "gpt", "codex"
    OFF = ("apps", "plugins", "browser_use", "computer_use")    # connectors, and what acts outside the sandbox

    def __init__(self):
        self._catalog, self.cli_update = None, None

    def home(self) -> Path:
        return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")

    def latest(self) -> str:
        with urllib.request.urlopen(CODEX_LATEST, timeout=15) as r:
            return json.load(r)["version"]

    def keep_current(self) -> None:
        """At most once a day, before the catalog is read: updates the CLI when it is behind. Never stops a call."""
        stamp, today = runs_dir().parent / "codex-update.json", datetime.date.today().isoformat()
        try:
            if json.loads(stamp.read_text(encoding="utf-8")).get("checked") == today:
                return
        except (OSError, ValueError, AttributeError):
            pass
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text(json.dumps({"checked": today}), encoding="utf-8")   # first, so a failure is not retried all day
        ask = lambda *args, t=60: spawn(self.exe() + list(args), "", Path.cwd(), timeout=t)
        installed = ask("--version")["out"].strip()
        try:
            newest = self.latest()
        except Exception as e:      # offline, or a reply broken off halfway
            self.cli_update = {"state": "failed", "installed": installed, "error": f"cannot read the latest release: {e!r}"}
            return
        if installed and version(installed) >= version(newest):
            return
        env = child_env()
        if os.environ.get("SystemRoot"):   # Windows' own tar first: Git Bash's GNU tar reads C:\ as a host name
            env["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32") + os.pathsep + env.get("PATH", "")
        raw = spawn(self.exe() + ["update"], "", Path.cwd(), timeout=600, env=env)
        now = ask("--version")["out"].strip()
        done = raw["code"] == 0 and version(now) >= version(newest)
        self.cli_update = {"state": "updated" if done else "failed", "installed": now or installed, "latest": newest}
        if not done:
            self.cli_update["error"] = (raw["err"] or raw["out"]).strip()[-500:] or f"exit code {raw['code']}"

    def catalog(self) -> dict[str, list[str]] | None:
        if self._catalog is None:
            self.require()
            try:
                self.keep_current()
            except Exception as e:      # keeping the CLI current never stops a call, not even a stamp it cannot write
                self.cli_update = {"state": "failed", "error": f"{type(e).__name__}: {e}"}
            raw = spawn(self.exe() + ["debug", "models"], "", Path.cwd(), timeout=120)
            try:
                models = json.loads(raw["out"])["models"]
                self._catalog = {m["slug"]: [e["effort"] for e in m.get("supported_reasoning_levels", [])]
                                 for m in models if m.get("slug") and m.get("visibility") != "hide"}
            except (ValueError, KeyError, TypeError):
                raise Failed(f"cannot read the Codex model catalog: {(raw['err'] or raw['out']).strip()[:300]}")
        return self._catalog

    def off(self) -> list[str]:
        return [x for f in self.OFF for x in ("--disable", f)]

    def prepare(self, job: dict) -> None:
        """Every MCP server of the user's configuration is switched off unless the call names it."""
        prof, job["servers_off"], job["sandbox"] = job["profile"], [], []
        if not prof["read"]:            # blind: the user configuration is not read, so it has no servers,
            try:                        # but code still runs in the user's own kind of Windows sandbox
                with open(self.home() / "config.toml", "rb") as f:
                    kind = tomllib.load(f).get("windows", {}).get("sandbox")
            except (OSError, ValueError, AttributeError):
                kind = None
            if isinstance(kind, str) and re.fullmatch(r"[a-z-]+", kind):
                job["sandbox"] = ["-c", f'windows.sandbox="{kind}"']
            return
        raw = spawn(self.require() + self.off() + ["mcp", "list", "--json"], "", job["cwd"], timeout=120)
        try:
            servers = {s["name"]: s.get("enabled", True) for s in json.loads(raw["out"])}
        except (ValueError, KeyError, TypeError):
            raise Failed(f"cannot read Codex's MCP servers, so cannot switch them off: "
                         f"{(raw['err'] or raw['out']).strip()[:300]}")
        unknown = [c for c in prof["connectors"] if c not in servers]
        if unknown:
            raise Failed(f"no Codex MCP server called {', '.join(unknown)}; configured: {', '.join(servers) or 'none'}")
        job["servers_off"] = [n for n, on in servers.items() if on and n not in prof["connectors"]]
        job["servers_on"] = [n for n in prof["connectors"] if not servers[n]]    # named, but off in the config
        odd = [n for n in job["servers_off"] + job["servers_on"] if not re.fullmatch(r"[A-Za-z0-9_-]+", n)]
        if odd:     # Codex reads a quoted key in -c as a new server, so only bare names can be switched off
            raise Failed(f"cannot switch the Codex MCP server {', '.join(odd)}: its name needs quotes")

    def run(self, job: dict) -> dict:
        prof = job["profile"]
        opts = ["-m", job["model"], "-c", 'approval_policy="never"',
                "-c", f'sandbox_mode="{"workspace-write" if prof["write"] else "read-only"}"',
                "-c", f'web_search="{"live" if prof["web"] else "disabled"}"']
        if job["effort"]:
            opts += ["-c", f'model_reasoning_effort="{job["effort"]}"']
        if not prof["read"]:
            opts += ["--ignore-user-config"] + job.get("sandbox", [])
        opts += self.off()
        for name in job.get("servers_off", []):
            opts += ["-c", f"mcp_servers.{name}.enabled=false"]
        for name in job.get("servers_on", []):
            opts += ["-c", f"mcp_servers.{name}.enabled=true"]
        opts += ["--skip-git-repo-check", "--json"]
        if job["thread"]:
            argv = self.require() + ["exec", "resume"] + opts + [job["thread"], "-"]
        else:
            argv = self.require() + ["exec"] + opts + ["-"]
        return spawn(argv, job["text"], job["cwd"])

    def session(self, thread: str) -> list[dict]:
        hits = sorted((self.home() / "sessions").glob(f"*/*/*/rollout-*{thread}.jsonl")) if thread else []
        return jsonl(hits[-1].read_text(encoding="utf-8", errors="replace")) if hits else []

    def read(self, job: dict, raw: dict) -> dict:
        got = {"thread": job["thread"] or ""}
        errors, failed = [], raw["code"] != 0
        for ev in jsonl(raw["out"]):
            kind = ev.get("type")
            if kind == "thread.started":
                got["thread"] = ev.get("thread_id", "")
            elif kind == "item.completed" and (ev.get("item") or {}).get("type") == "agent_message":
                got["answer"] = ev["item"].get("text", "")
            elif kind == "turn.completed" and isinstance(ev.get("usage"), dict):
                u = ev["usage"]
                got["spent"] = {"input": u.get("input_tokens"), "output": u.get("output_tokens"),
                                "cache_read": u.get("cached_input_tokens"), "cache_write": u.get("cache_write_input_tokens")}
            elif kind in ("error", "turn.failed"):     # an error event alone may be a retry that still answers
                failed = failed or kind == "turn.failed"
                errors.append(ev.get("message") or (ev.get("error") or {}).get("message") or json.dumps(ev))
        for ev in self.session(got["thread"]):
            payload = ev.get("payload") or {}
            if ev.get("type") == "turn_context":
                got["model"], got["effort"] = payload.get("model"), payload.get("effort")
            elif payload.get("type") == "token_count" and payload.get("rate_limits"):
                got["usage"] = windows(payload["rate_limits"])
        if failed or errors and not got.get("answer"):
            got["error"] = "\n".join(errors) or raw["err"].strip()[-2000:] or f"exit code {raw['code']}"
        return got

    def usage(self) -> dict | str:
        """Asks Codex's app server for the rate limits; this calls no model."""
        if self.exe() is None:
            return f"unavailable: '{self.cli}' is not installed"
        try:
            p = subprocess.Popen(self.exe() + ["app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, text=True, encoding="utf-8", env=child_env())
        except OSError:
            return "not reported"
        timer = threading.Timer(60, p.kill)
        timer.start()
        try:
            def ask(i: int, method: str, params) -> dict:
                p.stdin.write(json.dumps({"id": i, "method": method, "params": params}) + "\n")
                p.stdin.flush()
                for line in p.stdout:
                    msg = json.loads(line) if line.strip().startswith("{") else {}
                    if msg.get("id") == i:
                        return msg.get("result") or {}
                return {}
            ask(1, "initialize", {"clientInfo": {"name": "route", "version": str(FORMAT)}})
            p.stdin.write(json.dumps({"method": "initialized", "params": {}}) + "\n")
            result = ask(2, "account/rateLimits/read", None)
            return windows(result.get("rateLimits") or result.get("rate_limits"))
        except (OSError, ValueError):
            return "not reported"
        finally:
            timer.cancel()
            p.kill()


class Claude(Provider):
    """Claude through the Claude command line, started as an outsider: no rules files, memory, skills or hooks."""
    name, cli = "claude", "claude"
    families = ("claude", "fable", "opus", "sonnet", "haiku")

    def spell(self, name: str) -> str:
        """'opus-5.5' or 'Opus 5.5' -> 'claude-opus-5-5', the spelling the command line takes; aliases stay."""
        if not re.search(r"\d", name):
            return name.strip()
        words = tokens(name.replace(".", "-"))
        return "-".join(words if words[0] == "claude" else ["claude"] + words)

    def grants(self, prof: dict) -> dict:
        return {"code": "not given: route starts Claude without a shell, as its sandbox cannot be switched on "
                        "from here"} if prof["code"] else {}

    def prepare(self, job: dict) -> None:
        """A named connector is one of the user's MCP servers: the project's .mcp.json, then ~/.claude.json."""
        job["servers"] = {}
        if not job["profile"]["connectors"]:
            return
        found = {}
        for path, keys in ((job["cwd"] / ".mcp.json", [["mcpServers"]]),
                           (Path.home() / ".claude.json", [["projects", job["cwd"].as_posix(), "mcpServers"],
                                                           ["mcpServers"]])):
            try:
                data = json.loads(text_of(path))
            except (OSError, ValueError):
                continue
            for key in keys:
                node = data
                for k in key:
                    node = node.get(k, {}) if isinstance(node, dict) else {}
                for name, cfg in (node.items() if isinstance(node, dict) else []):
                    found.setdefault(name, cfg)
        unknown = [c for c in job["profile"]["connectors"] if c not in found]
        if unknown:
            raise Failed(f"no Claude MCP server called {', '.join(unknown)}; configured: {', '.join(found) or 'none'}")
        job["servers"] = {c: found[c] for c in job["profile"]["connectors"]}

    def run(self, job: dict) -> dict:
        prof = job["profile"]
        tools = (["Read", "Grep", "Glob"] if prof["read"] else []) + (["Edit", "Write"] if prof["write"] else []) \
            + (["WebSearch", "WebFetch"] if prof["web"] else [])
        allowed = tools + [f"mcp__{name}" for name in job.get("servers", {})]
        argv = self.require() + ["-p", "--safe-mode", "--restricted", "--strict-mcp-config",
                             "--permission-prompts", "none", "--output-format", "stream-json", "--verbose",
                             "--model", job["model"], "--tools", ",".join(tools)]
        if allowed:
            argv += ["--allowedTools", ",".join(allowed)]
        if job.get("servers"):
            argv += ["--mcp-config", json.dumps({"mcpServers": job["servers"]})]
        if job["effort"]:
            argv += ["--effort", job["effort"]]
        if job["thread"]:
            argv += ["--resume", job["thread"]]
        return spawn(argv, job["text"], job["cwd"])

    def read(self, job: dict, raw: dict) -> dict:
        got, result, limits = {"thread": job["thread"] or ""}, None, []
        for ev in jsonl(raw["out"]):
            if ev.get("type") == "system" and ev.get("subtype") == "init":
                got["thread"] = ev.get("session_id") or got["thread"]
            elif ev.get("type") == "rate_limit_event":
                limits.append(ev.get("rate_limit_info") or {})
            elif ev.get("type") == "result":
                result = ev
        if result:
            got["thread"] = result.get("session_id") or got["thread"]
            used = result.get("modelUsage") or {}
            if used:
                got["model"] = max(used, key=lambda m: (used[m] or {}).get("outputTokens", 0))
                total = lambda key: sum((u or {}).get(key) or 0 for u in used.values())
                got["spent"] = {"input": total("inputTokens"), "output": total("outputTokens"),
                                "cache_read": total("cacheReadInputTokens"),
                                "cache_write": total("cacheCreationInputTokens")}
            if result.get("is_error") is False and isinstance(result.get("result"), str):
                got["answer"] = result["result"]
            else:
                got["error"] = str(result.get("result") or result.get("subtype") or "error result")
        if raw["code"] != 0 and "error" not in got or not result:
            got["error"] = raw["err"].strip()[-2000:] or raw["out"].strip()[-2000:] or f"exit code {raw['code']}"
        got["usage"] = self.left(limits)
        return got

    @staticmethod
    def left(infos: list[dict]) -> dict | str:
        """The windows the last rate limit event names; utilization is the share used, 0 to 1."""
        found = {}
        for info in infos:
            found.update(info.get("unifiedWindows") or {})
            if info.get("rateLimitType") and info["rateLimitType"] not in found:
                found[info["rateLimitType"]] = {"resetsAt": info.get("resetsAt"), "status": info.get("status")}
        out = {}
        for kind, w in found.items():
            used = w.get("utilization")
            out[{"five_hour": "5h", "seven_day": "week"}.get(kind, kind)] = {
                "left": f"{max(0, round(100 - used * 100))}%" if isinstance(used, (int, float)) else "not reported",
                "resets": when(w.get("resetsAt"))}
        return complete(out)


PROVIDERS: list[Provider] = [Codex(), Claude()]


# ---------------------------------------------------------------- names, roles

def tokens(name: str) -> list[str]:
    return [t for t in re.split(r"[\s_\-/]+", name.strip().lower()) if t]


def version(model_id: str) -> tuple:
    for t in tokens(model_id):
        if re.fullmatch(r"\d+(?:\.\d+)*", t):
            return tuple(int(x) for x in t.split("."))
    return ()


def resolve(name: str) -> tuple[Provider, str, list[str] | None]:
    """The provider, the model id and its efforts (None: not checked) for a name. Fails before any model call."""
    want = tokens(name)
    if not want:
        raise Failed("a model or a role is needed: --model NAME or --role ROLE")
    for p in PROVIDERS:
        if p.families and any(t in p.families for t in want):
            return p, p.spell(name), None
    everything, missing = {}, []
    for p in PROVIDERS:
        try:
            cat = p.catalog()
        except Unavailable as e:
            missing.append(str(e))
            continue
        if cat is None:
            continue
        everything[p.name] = sorted(cat)
        for mid in cat:
            if mid.lower() == name.strip().lower():
                return p, mid, cat[mid]
        hits = [mid for mid in cat if set(want) <= set(tokens(mid))]
        if len(hits) > 1 and not any(re.search(r"\d", t) for t in want):    # a bare family name
            top = max(version(h) for h in hits)
            hits = [h for h in hits if version(h) == top] if top else hits
        if len(hits) == 1:
            return p, hits[0], cat[hits[0]]
        if hits:
            raise Failed(f"'{name}' matches more than one model: {', '.join(sorted(hits))}")
    families = {p.name: list(p.families) for p in PROVIDERS if p.families}
    if missing:
        raise Unavailable(f"no available provider offers a model called '{name}'; {'; '.join(missing)}")
    raise Failed(f"no provider offers a model called '{name}'. Catalog: {json.dumps(everything)}; "
                 f"names passed on as given when they contain: {json.dumps(families)}")


def table(text: str) -> list[dict]:
    """The rows of the first Markdown table in the text, keyed by the lower-cased header cells."""
    rows, head = [], None
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            if head:
                break
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if head is None:
            head = [c.lower() for c in cells]
        elif not all(re.fullmatch(r":?-+:?", c) for c in cells if c):
            rows.append(dict(zip(head, cells)))
    return rows


def role_row(role: str) -> dict:
    path = map_file()
    if not path.is_file():
        raise Failed(f"there is no model map: a role needs one (or give --model). Looked in: "
                     f"{', '.join(str(x) for x in map_places())}; set ROUTE_WORKBENCH or ROUTE_MODEL_MAP")
    rows = [r for r in table(text_of(path)) if r.get("role")]
    for r in rows:
        if r["role"].strip("` ").lower() == role.strip().lower():
            if not r.get("use"):
                raise Failed(f"role '{role}' in {path} names no model in its Use column")
            return dict(r, map=str(path))
    raise Failed(f"role '{role}' is not in the model map {path}; its roles: "
                 f"{', '.join(r['role'] for r in rows) or 'none'}")


# ---------------------------------------------------------------- profile, shape, Run Log

def profile(blind: bool, write: bool, connectors: list[str], row: dict | None) -> dict:
    """The defaults, widened by the role's row (an optional Profile cell, such as `write, connector:NAME`),
    then by the call."""
    prof = dict(PROFILE, connectors=list(connectors or []))
    for word in (w for w in re.split(r"[,\s`]+", (row or {}).get("profile", "")) if w):
        if word == "write":
            prof["write"] = True
        elif word.startswith("connector:") and word[10:]:
            prof["connectors"].append(word[10:])
        else:
            raise Failed(f"the model map's Profile cell has '{word}'; it takes write and connector:NAME")
    prof["write"] = prof["write"] or write
    prof["connectors"] = sorted(set(prof["connectors"]))
    prof["read"] = not blind
    if blind and prof["connectors"]:
        raise Failed("a connector needs the user's configuration, which --blind leaves out")
    return prof


def check_write(cwd: Path) -> None:
    """Writing only in a git worktree, never in a repository's main checkout."""
    raw = spawn(["git", "rev-parse", "--git-dir", "--git-common-dir"], "", cwd, timeout=60)
    dirs = raw["out"].splitlines()
    if raw["code"] != 0 or len(dirs) != 2:
        raise Failed(f"--write works only in a git worktree, and {cwd} is in no git repository")
    if (cwd / dirs[0]).resolve() == (cwd / dirs[1]).resolve():
        raise Failed(f"--write works only in a git worktree, never in a repository's main checkout: {cwd}")


def review_of(answer: str) -> dict | str:
    """The last fenced json block of an answer in the review shape, or why there is none."""
    blocks = re.findall(r"```json\s*\n(.*?)\n\s*```", answer, re.S | re.I)
    if not blocks:
        return "not in shape: no json block"
    try:
        found = json.loads(blocks[-1])
    except ValueError as e:
        return f"not in shape: {e}"
    if not isinstance(found, dict) or not isinstance(found.get("findings"), list):
        return "not in shape: no findings list"
    return found


def runlog() -> Path | None:
    """The Run Log helper: ROUTE_RUNLOG, config runlog, or tools/run-log/runlog.py in the Workbench."""
    cfg = config()
    for value in (os.environ.get("ROUTE_RUNLOG"), cfg.get("runlog")):
        if value:
            return Path(value).expanduser()
    for place in map_places():
        helper = place.parent / "tools" / "run-log" / "runlog.py"
        if helper.is_file():
            return helper
    return None


def mark(meta: dict, work_item: str | None, stage: str | None) -> dict:
    """Writes work item, stage and outcome for this run into the Run Log; never stops the call."""
    if not work_item or not stage:
        return {"state": "skipped", "why": "the call gave no --work-item and --stage"}
    helper = runlog()
    if not helper or not helper.is_file():
        return {"state": "skipped", "why": "no Run Log helper found (ROUTE_RUNLOG, config runlog, Workbench)"}
    if not meta.get("thread"):
        return {"state": "skipped", "why": "the provider reported no session id"}
    raw = spawn([sys.executable, "-I", str(helper), "mark", "--session-id", meta["thread"], "--work-item",
                 work_item, "--stage", stage, "--outcome", "done" if meta["state"] == "ok" else "failed"],
                "", Path.cwd(), timeout=60)
    if raw["code"] != 0:
        return {"state": "failed", "error": (raw["err"] or raw["out"]).strip()[-300:] or f"exit code {raw['code']}"}
    return {"state": "marked", "work_item": work_item, "stage": stage, "session": meta["thread"],
            "missing": "model, tokens and time come from Claude Code's telemetry export, which has no GPT "
                       "runs and does not reach Claude runs started by route yet (issue 115); route's own "
                       "record keeps them"}


# ---------------------------------------------------------------- runs

def new_run(provider: str) -> Path:
    run = runs_dir() / f"{time.strftime('%Y%m%d-%H%M%S')}-{provider}-{secrets.token_hex(3)}"
    run.mkdir(parents=True)
    return run


def records() -> list[dict]:
    """The records of this Route, newest first. Older records stay where they are and are skipped."""
    out, root = [], runs_dir()
    for d in (root.iterdir() if root.is_dir() else []):
        try:
            meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(meta, dict) and meta.get("route") == FORMAT:
            out.append(meta)
    return sorted(out, key=lambda m: (m.get("started", ""), m.get("run", "")), reverse=True)


def find(label: str) -> dict:
    for meta in records():
        if label in (meta.get("name"), meta.get("run")) and meta.get("thread"):
            return meta
    raise Failed(f"no run with a thread is labelled '{label}'; see `route.py list`")


def brief(a) -> str:
    if a.text is not None:
        text = a.text
    else:
        try:
            text = text_of(Path(a.brief))
        except OSError as e:
            raise Failed(f"cannot read the brief: {e}")
    if not text.strip():
        raise Failed("the brief is empty")
    return text


def execute(p: Provider, job: dict, label: str | None, row: dict | None) -> int:
    if job["profile"]["write"] and not job["blind"]:
        check_write(job["cwd"])
    p.prepare(job)
    run = new_run(p.name)
    job["run"] = run
    if job["blind"] and not job["thread"]:
        job["cwd"] = run / "blind"          # an empty folder, kept so that a continued thread finds its session
        job["cwd"].mkdir()
    if job["shape"] == "review":
        job["text"] += SHAPE
    (run / "brief.md").write_text(job["text"], encoding="utf-8")
    started = time.time()
    raw = p.run(job)
    (run / "output.jsonl").write_text(raw["out"], encoding="utf-8")
    if raw["err"].strip():
        (run / "stderr.txt").write_text(raw["err"], encoding="utf-8")
    got = p.read(job, raw)
    answer = (got.get("answer") or "").strip()
    reported = got.get("model") or ""
    error = got.get("error") or ""
    if error and LIMIT.search(error):
        state = "limit"
    elif error:
        state = "error"
    elif not answer:
        state, error = "error", "the answer was empty"
    elif reported and job["checked"] and reported != job["model"]:
        state, error = "error", f"asked for {job['model']}, but the provider says {reported} ran"
    else:
        state = "ok"
    meta = {
        "route": FORMAT, "run": run.name, "state": state, "provider": p.name,
        "model_asked": job["model"], "model": reported or job["model"],
        "model_reported": reported or "not reported",
        "effort": got.get("effort") or job["effort"] or "default", "effort_asked": job["effort"] or "default",
        "thread": got.get("thread") or "", "name": label or run.name, "role": job.get("role"),
        "cwd": str(job["cwd"]), "blind": job["blind"], "write": job["profile"]["write"],
        "web": job["profile"]["web"], "profile": job["profile"], "shape": job["shape"],
        "tokens": got.get("spent") or "not reported", "usage": got.get("usage") or "not reported",
        "started": datetime.datetime.fromtimestamp(started).isoformat(timespec="milliseconds"),
        "seconds": round(time.time() - started),
    }
    if error:
        meta["error"] = error.strip()
    if state == "limit":
        m = RESETS.search(error)
        meta["resets"] = m.group(1).strip() if m else "not reported"
    if p.grants(job["profile"]):
        meta["not_given"] = p.grants(job["profile"])
    if updates():
        meta["cli_update"] = updates()
    meta["run_log"] = mark(meta, job.get("work_item"), job.get("stage"))
    if row is not None and state != "ok":
        meta["if_unavailable"] = row.get("if unavailable") or "stop and tell the user"
    if row is not None:
        meta["model_map"] = row.get("map", "")     # which map the role came from
    (run / "answer.md").write_text(answer, encoding="utf-8")
    if job["shape"] == "review" and state == "ok":
        meta["review"] = review_of(answer)
    (run / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    show(dict(meta, answer=answer))
    return {"ok": 0, "limit": 3}.get(state, 1)   # 2 is argparse's code for a wrong command line


def updates() -> dict:
    """What keeping a command line current did in this call, per provider; empty when nothing happened."""
    return {p.name: p.cli_update for p in PROVIDERS if p.cli_update}


def show(obj) -> None:
    sys.stdout.write(json.dumps(obj, indent=1, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- commands

def cmd_send(a) -> int:
    row = role_row(a.role) if a.role else None
    model = a.model or (row or {}).get("use")
    effort = a.effort or (row or {}).get("effort") or None
    if not model:
        raise Failed("a model or a role is needed: --model NAME or --role ROLE")
    p, mid, efforts = resolve(model)
    p.require()
    if effort and efforts is not None and effort not in efforts:
        raise Failed(f"{mid} does not offer effort '{effort}'; it offers: {', '.join(efforts)}")
    cwd = Path(a.cd or os.getcwd()).resolve()
    if not cwd.is_dir():
        raise Failed(f"{cwd} is not a folder")
    job = {"model": mid, "effort": effort, "text": brief(a), "cwd": cwd, "blind": a.blind,
           "profile": profile(a.blind, a.write, a.connector, row), "thread": None, "checked": efforts is not None,
           "role": a.role, "shape": a.shape or ("review" if a.role in REVIEW_ROLES else None),
           "work_item": a.work_item, "stage": a.stage}
    return execute(p, job, a.name, row)


def cmd_continue(a) -> int:
    last = find(a.label)
    p = next((x for x in PROVIDERS if x.name == last["provider"]), None)
    if p is None:
        raise Failed(f"the thread '{a.label}' belongs to provider '{last['provider']}', which Route no longer has")
    p.require()
    effort = a.effort or (None if last.get("effort_asked") in (None, "default") else last["effort_asked"])
    efforts = (p.catalog() or {}).get(last["model_asked"])
    if a.effort and efforts and a.effort not in efforts:
        raise Failed(f"{last['model_asked']} does not offer effort '{a.effort}'; it offers: {', '.join(efforts)}")
    blind = last.get("blind", False)
    job = {"model": last["model_asked"], "effort": effort, "text": brief(a), "cwd": Path(last["cwd"]),
           "blind": blind, "profile": last.get("profile") or profile(blind, last.get("write", False), [], None),
           "thread": last["thread"], "checked": p.catalog() is not None, "role": last.get("role"),
           "shape": last.get("shape"), "work_item": a.work_item, "stage": a.stage}
    try:
        row = role_row(last["role"]) if last.get("role") else None
    except Failed:
        row = {}
    return execute(p, job, last.get("name"), row)


def cmd_list(a) -> int:
    seen, out = set(), []
    for meta in records():
        if meta.get("name") in seen:
            continue
        seen.add(meta.get("name"))
        out.append({k: meta.get(k) for k in ("name", "run", "state", "provider", "model", "effort", "thread",
                                             "started", "blind", "write")})
    show(out[:a.limit])
    return 0


def cmd_models(a) -> int:
    out = {}
    for p in PROVIDERS:
        try:
            p.require()
            out[p.name] = p.catalog() if p.catalog() is not None else \
                f"no catalog: names with {', '.join(p.families)} are passed on as given"
        except Unavailable as e:
            out[p.name] = str(e)
    show(dict(out, cli_update=updates()) if updates() else out)
    return 0


def cmd_usage(a) -> int:
    show({p.name: p.usage() for p in PROVIDERS})
    return 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="route.py", description="Hand a task to another model.")
    sub = ap.add_subparsers(dest="command", required=True)

    def task_args(sp):
        g = sp.add_mutually_exclusive_group(required=True)
        g.add_argument("--brief", help="a file with the task")
        g.add_argument("--text", help="the task as text")
        sp.add_argument("--effort", help="an effort the model offers; left out: the provider's default")
        sp.add_argument("--work-item", help="for the Run Log: owner/repo#N or plans/<file>")
        sp.add_argument("--stage", help="for the Run Log: the stage this run is, as the Run Log helper names it")

    s = sub.add_parser("send", help="send a task to a model or a role")
    s.add_argument("--model", help="a model name, matched against the provider's catalog")
    s.add_argument("--role", help="a role from the model map")
    s.add_argument("--name", help="a label for the thread; a label used again points at the newest run")
    s.add_argument("--blind", action="store_true", help="the brief only, no project folder")
    s.add_argument("--write", action="store_true", help="the receiver may change files; only in a git worktree")
    s.add_argument("--connector", action="append", default=[], help="an MCP server the receiver may use")
    s.add_argument("--shape", choices=["review"], help="the answer also as JSON in the review shape")
    s.add_argument("--web", action="store_true", help="kept for older calls: web search is on by default")
    s.add_argument("--cd", help="the project folder (default: the current one)")
    task_args(s)
    c = sub.add_parser("continue", help="continue a thread by its label or run id")
    c.add_argument("label")
    task_args(c)
    lst = sub.add_parser("list", help="labels and their newest run")
    lst.add_argument("--limit", type=int, default=30)
    sub.add_parser("models", help="models and efforts per provider")
    sub.add_parser("usage", help="the usage that is left, per provider")
    return ap


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    a = parser().parse_args(argv)
    try:
        return {"send": cmd_send, "continue": cmd_continue, "list": cmd_list,
                "models": cmd_models, "usage": cmd_usage}[a.command](a)
    except Failed as e:
        result = {"state": e.state, "error": str(e), **({"cli_update": updates()} if updates() else {})}
        if a.command == "send" and a.role:
            try:
                result["if_unavailable"] = role_row(a.role).get("if unavailable") or "stop and tell the user"
            except Failed:
                pass
        show(result)
        return 4 if e.state == "unavailable" else 1


if __name__ == "__main__":
    sys.exit(main())
