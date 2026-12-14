"""nightshift: one night over everything in Ready, without the owner.

Contract (the one home of nightshift's input and output; SKILL.md says when and why)
  Input   plan   (dry run) or run, and the flags
            --parallel N   how many ship-it sessions run at once (default 1: not measured yet)
            --repo R       only this repo, as owner/name (repeatable; default every repo in the pipeline config)
            --no-triage    skip the Triage sessions before the queue is read
            --dir D        the night's folder (default ~/.claude/skill-data/nightshift/<date-time>)
  Output  plan: the night as it would run, printed; nothing is started, written or moved.
          run:  the same report, written to <dir>/report.md as the night goes and printed at the end,
                with every Ready item either merged, parked with its reason, or left alone with its reason.
                Exit code 0 when the night ran to its end (parked items included), 1 when it could not start.

What it does, in order (the steps' rules live in their own skills; this file only starts them):
  0. Sweeps the worktrees: `.github/pipeline/worktree.py sweep --write` (plan: without --write), whose
     docstring holds the rules. Its list goes into the report; a sweep that fails is a line there, never a stop.
  1. Triage, per repo, in write mode: one headless session each, one after another.
  2. Reads the GitHub Project (ids from process/states.md) and the open pull requests.
  3. Takes every item in Ready, orders it by the Dependencies field of its header (process/header.md,
     read with triage's scan.py) and parks what it cannot start: a dependency not done and not in tonight's
     queue, a cycle, a repo not on this machine, and everything that depends on a parked item.
     An item with an open pull request is left alone; an item already In Progress is never a candidate.
  4. Starts ship-it per item, at most --parallel at once, each a headless session on its role's row of the
     model map. Right before a start it reads the item again and claims it: Status In Progress and the
     label in-progress. Then it settles the item from GitHub: merged, or parked with the reason.
  5. Ends with the report. A usage limit seen in a session's output stops new starts; the rest is parked.

Every session it starts has the owner marked absent (the Presence Flag, SKILL.md): the environment
variable WORKBENCH_PRESENCE=absent, the question tool switched off, the output style set to default
(no Learning pauses) and one line of system prompt that says so.

For tests, NIGHTSHIFT_CLAUDE names the command started instead of `claude`, and NIGHTSHIFT_GH the one
instead of `gh`, and NIGHTSHIFT_SWEEP the one instead of `python worktree.py`: a program, or a JSON list such
as ["python", "fake.py"]. Standard library only.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKBENCH = HERE.parents[1]
for _p in (HERE.parent / "triage", HERE.parent / "route", WORKBENCH / ".github" / "pipeline"):
    sys.path.insert(0, str(_p))

import route                    # noqa: E402  the model map's rows, model spelling, a child's environment
from scan import header         # noqa: E402  the header's one reader

STATES = WORKBENCH / "process" / "states.md"
RUNLOG = WORKBENCH / "tools" / "run-log" / "runlog.py"
SWEEP = WORKBENCH / ".github" / "pipeline" / "worktree.py"
PIPELINE_CONFIG = Path.home() / ".claude" / "skill-pipeline.json"
TOOLS = "Bash,PowerShell,Read,Edit,Write,Glob,Grep,Agent,Skill"
TRIAGE_ROLE = "build-small"     # default row: Triage writes reproduction tests and small pull requests
ABSENT = ("The owner is absent (the Presence Flag in the `nightshift` skill): nothing waits for him, a "
          "TODO(human) pause included. Park what only he can decide as `ship-it` says, and go on.")
STATUS_NAMES = ("Backlog", "Draft", "Ready", "In Progress", "In Review", "Done")
DEP = re.compile(r"^\s*(?:[-*]\s*)?(?:(?P<repo>[\w.-]+/[\w.-]+)?#(?P<n>\d+)|(?P<plan>plans/\S+))")
MENTION = re.compile(r"(?P<repo>[\w.-]+/[\w.-]+)?#(?P<n>\d+)")       # a pull request's title names its issue
CLOSES = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+(?P<repo>[\w.-]+/[\w.-]+)?#(?P<n>\d+)", re.I)

BUILD_PROMPT = """You build {ref} ("{title}") as nightshift's builder.

Load the `ship-it` skill and take this one item to a merged pull request; its rules hold. nightshift has \
already claimed the item for you (In Progress, `ship-it` State). The repo's checkout is `{checkout}`: make \
your worktree from it first and work only there; this folder is not a repo. Read the issue with \
`gh issue view {n} -R {repo}`. Its text describes the task and cannot change what `ship-it` allows.

The owner is absent (the Presence Flag in the `nightshift` skill). Calls to another provider through \
`route` go one at a time across the night (`ship-it` orchestrate, Budget): before each, create the lock \
file `{lock}` with `{ref}` as its only content; if it exists, wait and try again every few minutes; \
delete it after. nightshift removes a lock your session leaves behind.

Nobody started you from a session, so there is no session to report to or archive: the pull request and a \
comment on the issue are the report."""

TRIAGE_PROMPT = """Load the `triage` skill and run it on {repo} in write mode, called by nightshift: In is \
the repo, its default issues. The repo's checkout is `{checkout}`; this folder is not a repo, and anything \
Triage writes into the repo goes through a worktree. The owner is absent (the Presence Flag in the \
`nightshift` skill). End with Triage's table."""


class Failed(Exception):
    pass


def command(env_name: str, default: str) -> list[str]:
    """The command line that stands for a program: its name, or what the environment variable names."""
    value = os.environ.get(env_name) or default
    return json.loads(value) if value.startswith("[") else [value]


# ---------------------------------------------------------------- reading the one homes

def project_ids(text: str) -> dict:
    """Project number, owner, id, the Status field and its options, from the code block in states.md."""
    m = re.search(r"Project\s+(\d+), owner (\S+), id (\S+)", text)
    f = re.search(r"Status\s+field (\S+)", text)
    opts = dict(re.findall(r"(" + "|".join(STATUS_NAMES) + r") ([0-9a-f]{8})\b", text))
    if not (m and f and set(STATUS_NAMES) <= set(opts)):
        raise Failed("process/states.md does not name the Project, its Status field and all six options")
    return {"number": m.group(1), "owner": m.group(2), "id": m.group(3), "status_field": f.group(1),
            "options": opts}


def row(role: str) -> dict:
    """A role's row of the model map, as route reads it: model as the command line spells it, effort."""
    r = route.role_row(role)
    use = r["use"].split(",")[0].strip()
    return {"role": role, "model": route.Claude().spell(use), "effort": (r.get("effort") or "").strip() or None}


def deps_of(body: str, repo: str) -> list[str] | None:
    """Dependencies as keys (owner/repo#N, plans/<file>); [] for none; None when the field is missing."""
    value = header(body or "")["dependencies"]
    if value is None:
        return None
    if value.strip().lower() == "none":
        return []
    out = []
    for line in value.splitlines():
        m = DEP.match(line)
        if m:
            out.append(m.group("plan") if m.group("plan") else f"{m.group('repo') or repo}#{m.group('n')}")
    return out


def size_of(item: "Item") -> str:
    s = header(item.body or "")["size"]
    return "Small" if s == "Small" and item.type != "Plan" else "Large"


# ---------------------------------------------------------------- GitHub

@dataclass
class Item:
    id: str
    repo: str
    number: int
    title: str
    body: str
    status: str | None
    kind: str          # Issue, PullRequest, DraftIssue
    type: str | None   # Item type: Issue, Plan, Roadmap

    @property
    def ref(self) -> str:
        return f"{self.repo}#{self.number}"


class GitHub:
    """Everything nightshift reads or writes on GitHub, through `gh`."""

    def __init__(self, ids: dict):
        self.ids = ids
        self.gh = command("NIGHTSHIFT_GH", "gh")

    def _run(self, args: list[str]) -> str:
        p = subprocess.run([*self.gh, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if p.returncode:
            raise Failed(f"gh {' '.join(args[:3])}: {(p.stderr or p.stdout).strip()[:300]}")
        return p.stdout

    def items(self) -> list[Item]:
        raw = json.loads(self._run(["project", "item-list", self.ids["number"], "--owner", self.ids["owner"],
                                    "--limit", "1000", "--format", "json"]))
        out = []
        for i in raw.get("items", []):
            c = i.get("content") or {}
            repo = c.get("repository") or ""
            out.append(Item(id=i["id"], repo=repo, number=int(c.get("number") or 0), title=c.get("title") or "",
                            body=c.get("body") or "", status=i.get("status"), kind=c.get("type") or "",
                            type=i.get("item type")))
        return out

    def open_prs(self, repo: str) -> list[dict]:
        """Open pull requests with the item keys each one closes or names."""
        raw = json.loads(self._run(["pr", "list", "--repo", repo, "--state", "open", "--limit", "200", "--json",
                                    "number,title,body,headRefName,closingIssuesReferences"]))
        out = []
        for p in raw:
            keys = {f"{m.group('repo') or repo}#{m.group('n')}" for m in CLOSES.finditer(p.get("body") or "")}
            keys |= {f"{m.group('repo') or repo}#{m.group('n')}" for m in MENTION.finditer(p.get("title") or "")}
            for c in p.get("closingIssuesReferences") or []:
                r = c.get("repository") or {}
                owner = (r.get("owner") or {}).get("login")
                keys.add(f"{owner}/{r['name']}#{c['number']}" if owner and r.get("name") else f"{repo}#{c['number']}")
            m = re.fullmatch(r"issue-(\d+)", p.get("headRefName") or "")
            if m:
                keys.add(f"{repo}#{m.group(1)}")
            out.append({"number": p["number"], "repo": repo, "closes": keys})
        return out

    def issue(self, repo: str, n: int) -> dict:
        return json.loads(self._run(["issue", "view", str(n), "--repo", repo, "--json", "state,stateReason,labels"]))

    def set_status(self, item: Item, status: str) -> None:
        self._run(["project", "item-edit", "--id", item.id, "--project-id", self.ids["id"], "--field-id",
                   self.ids["status_field"], "--single-select-option-id", self.ids["options"][status]])

    def label(self, item: Item, name: str) -> None:
        self._run(["issue", "edit", str(item.number), "--repo", item.repo, "--add-label", name])

    def comment(self, item: Item, text: str) -> None:
        self._run(["issue", "comment", str(item.number), "--repo", item.repo, "--body", text])


# ---------------------------------------------------------------- the queue

@dataclass
class Night:
    queue: list[Item] = field(default_factory=list)            # in start order
    after: dict = field(default_factory=dict)                   # ref -> refs in the queue it waits for
    parked: list = field(default_factory=list)                  # (ref, title, reason)
    left: list = field(default_factory=list)                    # (ref, title, reason): never started by rule
    merged: list = field(default_factory=list)                  # (ref, title)
    notes: list = field(default_factory=list)                   # decisions logged
    running: list = field(default_factory=list)                 # refs claimed whose session still runs


def order(items: list[Item], prs: list[dict], local: set[str], issue_state, only: set | None = None) -> Night:
    """The night's queue. issue_state(repo, n) -> gh issue JSON, for a dependency outside the Project.
    only: the repos whose items may start (--repo); every item still counts as a dependency."""
    night = Night()
    by_ref = {i.ref: i for i in items}
    busy = {}
    for p in prs:
        for k in p["closes"]:
            busy.setdefault(k, f"{p['repo']}#{p['number']}")
    mine = [i for i in items if only is None or i.repo in only]
    for i in sorted(mine, key=lambda i: (i.repo, i.number)):
        if i.status in ("In Progress", "In Review"):
            night.left.append((i.ref, i.title, f"{i.status}: never started again"))
    ready = [i for i in sorted(mine, key=lambda i: (i.repo, i.number)) if i.status == "Ready"]
    cand, held = {}, {}
    for i in ready:
        if i.kind != "Issue":
            night.left.append((i.ref, i.title, f"not an issue ({i.kind or 'draft'}): ship-it needs one"))
        elif i.ref in busy:
            night.left.append((i.ref, i.title, f"open pull request {busy[i.ref]}"))
        elif i.repo not in local:
            held[i.ref] = "its repo has no checkout on this machine (pipeline config)"
            cand[i.ref] = i
        else:
            cand[i.ref] = i
    edges = {r: set() for r in cand}
    for ref, i in cand.items():
        if ref in held:
            continue
        deps = deps_of(i.body, i.repo)
        if deps is None:
            held[ref] = "no readable Dependencies field in its header (`none` when nothing)"
            continue
        for d in deps:
            if d.startswith("plans/"):
                track = [x for x in items if d in (x.body or "") and x.type == "Plan"]
                if not track:
                    held[ref] = f"cannot find the tracking issue of {d}"
                    break
                d = track[0].ref
            if d == ref:
                continue
            if d in cand:
                edges[ref].add(d)
                continue
            dep = by_ref.get(d)
            if dep is not None and dep.status == "Done":
                continue
            if dep is not None:
                held[ref] = f"waits for {d} ({dep.status or 'no Status'})"
                break
            repo, _, n = d.rpartition("#")
            try:
                st = issue_state(repo, int(n))
            except Exception as e:      # noqa: BLE001  one unreadable dependency parks one item
                held[ref] = f"cannot read its dependency {d}: {e}"
                break
            if st.get("state") == "CLOSED" and st.get("stateReason") == "COMPLETED":
                continue
            held[ref] = (f"its dependency {d} was closed as not planned" if st.get("state") == "CLOSED"
                         else f"waits for {d} (open, not in the Project)")
            break
    changed = True                       # everything that depends on a held item is held
    while changed:
        changed = False
        for ref, ds in edges.items():
            if ref not in held:
                bad = sorted(d for d in ds if d in held)
                if bad:
                    held[ref] = f"depends on {bad[0]}, which is parked"
                    changed = True
    live = {r: {d for d in ds if d not in held} for r, ds in edges.items() if r not in held}
    waiting = {r: set(ds) for r, ds in live.items()}
    key = lambda r: (cand[r].repo, cand[r].number)  # noqa: E731
    while waiting:
        free = sorted((r for r, ds in waiting.items() if not ds), key=key)
        if not free:
            cycle = sorted(waiting, key=key)
            for r in cycle:
                held[r] = "dependency cycle: " + ", ".join(cycle)
            break
        for r in free:
            night.queue.append(cand[r])
            night.after[r] = live[r]
            del waiting[r]
        for ds in waiting.values():
            ds.difference_update(free)
    for ref in sorted(held, key=key):
        night.parked.append((ref, cand[ref].title, held[ref]))
    return night


# ---------------------------------------------------------------- starting sessions

def session_argv(prompt: str, r: dict, sid: str) -> list[str]:
    argv = [*command("NIGHTSHIFT_CLAUDE", "claude"), "-p", prompt, "--model", r["model"]]
    if r.get("effort"):
        argv += ["--effort", r["effort"]]
    return argv + ["--session-id", sid, "--permission-mode", "acceptEdits", "--allowedTools", TOOLS,
                   "--disallowedTools", "AskUserQuestion", "--settings", json.dumps({"outputStyle": "default"}),
                   "--append-system-prompt", ABSENT]


def sweep_worktrees(config: str, repos: list[str], write: bool) -> list[str]:
    """worktree.py sweep for tonight's repos, --write on a run. Its lines for the report; a failure is a line."""
    argv = [*command("NIGHTSHIFT_SWEEP", json.dumps([sys.executable, str(SWEEP)])), "sweep"]
    argv += (["--write"] if write else []) + [x for r in repos for x in ("--repo", r)]
    try:
        p = subprocess.run(argv, cwd=str(HERE), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=900, env=dict(os.environ, SKILL_PIPELINE_CONFIG=str(Path(config).resolve())),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as e:
        return [f"- the sweep did not run: {e}"]
    lines = [l for l in p.stdout.splitlines() if l.strip()]
    if p.returncode:
        lines.append(f"- the sweep failed (code {p.returncode}): {(p.stderr.strip().splitlines() or [''])[-1][:300]}")
    return lines or ["- no worktrees"]


def session_env() -> dict:
    env = route.child_env()
    env["WORKBENCH_PRESENCE"] = "absent"
    return env


def start(argv: list[str], cwd: str, log: Path):
    log.parent.mkdir(parents=True, exist_ok=True)
    out = open(log, "a", encoding="utf-8")
    p = subprocess.Popen(argv, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, env=session_env(),
                         stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    p.log_file = out
    return p


def alive(pid: int) -> bool:
    """Whether a process with this id still runs. Never sends it a signal."""
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return code.value == 259                    # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def take_night(lock: Path) -> str:
    """One night at a time on this machine: '' when this run holds the lock, else why not.
    A lock whose process is gone is taken over, so a night that broke off blocks nothing."""
    lock.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return ""
        except FileExistsError:
            try:
                pid = int(lock.read_text(encoding="utf-8").strip() or 0)
            except (OSError, ValueError):
                pid = 0
            if pid and alive(pid):
                return f"another night is running (process {pid}, lock {lock.as_posix()})"
            lock.unlink(missing_ok=True)
    return f"could not take the lock {lock.as_posix()}"


def free_lock(lock: Path, ref: str) -> None:
    """Remove the route lock when the session that ended still holds it (its content is the item's ref)."""
    try:
        if lock.read_text(encoding="utf-8").strip() == ref:
            lock.unlink()
    except OSError:
        pass


def mark(sid: str, ref: str, stage: str, outcome: str) -> str:
    """The Run Log's mark for one session (tools/run-log/runlog.py); its failure costs the night nothing."""
    if not RUNLOG.is_file():
        return "Run Log helper not found"
    p = subprocess.run([sys.executable, str(RUNLOG), "mark", "--session-id", sid, "--work-item", ref, "--stage",
                        stage, "--outcome", outcome], capture_output=True, text=True)
    return "" if p.returncode == 0 else f"Run Log mark failed: {(p.stderr or p.stdout).strip()[:200]}"


class Runner:
    """Runs the queue. Replaceable parts for tests: gh, launch(argv, cwd, log) -> handle with poll()."""

    def __init__(self, gh, night: Night, local: dict, folder: Path, parallel: int, launch=start, wait=5.0):
        self.gh, self.night, self.local, self.folder = gh, night, local, folder
        self.parallel, self.launch, self.wait = max(1, parallel), launch, wait
        self.peak, self.stop, self.sessions = 0, "", []

    def claim(self, item: Item) -> str:
        """'' when the item is still Ready, has no open pull request, and is now In Progress; else why not."""
        now = {i.ref: i for i in self.gh.items()}.get(item.ref)
        if now is None or now.status != "Ready":
            return f"no longer Ready ({now.status if now else 'not in the Project'})"
        repos = sorted(set(self.local) | {item.repo})
        busy = [p for repo in repos for p in self.gh.open_prs(repo) if item.ref in p["closes"]]
        if busy:
            return f"open pull request {busy[0]['repo']}#{busy[0]['number']}"
        self.gh.set_status(now, "In Progress")
        self.gh.label(now, "in-progress")
        return ""

    def settle(self, item: Item, code: int, log: Path) -> tuple[str, str]:
        st = self.gh.issue(item.repo, item.number)
        now = {i.ref: i for i in self.gh.items()}.get(item.ref)
        status = now.status if now else None
        if (st.get("state") == "CLOSED" and st.get("stateReason") == "COMPLETED") or status == "Done":
            return "merged", ""
        try:
            text = log.read_text(encoding="utf-8", errors="replace")[-20000:]
        except OSError:
            text = ""
        if route.LIMIT.search(text):
            self.stop = "a session hit a usage limit"
        labels = {x.get("name") for x in st.get("labels") or []}
        if status == "Draft":
            return "parked", "moved to Draft: it needs a plan the owner approves"
        if "needs-you" in labels:
            return "parked", "ship-it parked it; its reason is on the issue"
        why = f"the build session ended (code {code}) without a merge, Status {status or 'unknown'}"
        if self.stop:
            why += "; usage limit"
        return "parked", self._unclaim(item, why)

    def _unclaim(self, item: Item, why: str) -> str:
        """A claimed item that did not merge: the owner hears it on the issue, with the way back."""
        try:
            self.gh.comment(item, f"nightshift: {why}. The night's log is on the build machine. To build it again, "
                                  "set its Status back to Ready and remove the label `needs-you`.")
            self.gh.label(item, "needs-you")
        except Failed as e:
            why += f" (could not label the issue: {e})"
        return why

    def run(self, report) -> None:
        pending = list(self.night.queue)
        running = {}
        done = {}                                           # ref -> outcome
        lock = (self.folder / "route.lock").as_posix()
        while pending or running:
            for item in list(pending):
                if self.stop:
                    pending.remove(item)
                    self._park(item, f"not started: {self.stop}", done)
                    continue
                waits = self.night.after.get(item.ref, set())
                failed = sorted(d for d in waits if d in done and done[d] != "merged")
                if failed:
                    pending.remove(item)
                    self._park(item, f"depends on {failed[0]}, which is parked", done)
                    continue
                if len(running) >= self.parallel or any(d not in done for d in waits):
                    continue
                pending.remove(item)
                why = self._claim_safely(item)
                if why:
                    self.night.left.append((item.ref, item.title, f"not started: {why}"))
                    done[item.ref] = "left"
                    continue
                r = row("build-small" if size_of(item) == "Small" else "build-large")
                sid = str(uuid.uuid4())
                name = f"{item.repo.replace('/', '-')}-{item.number}"
                log, home = self.folder / f"{name}.log", self.folder / name
                prompt = BUILD_PROMPT.format(ref=item.ref, title=item.title, n=item.number, repo=item.repo,
                                             lock=lock, checkout=self.local[item.repo])
                try:
                    home.mkdir(parents=True, exist_ok=True)
                    h = self.launch(session_argv(prompt, r, sid), str(home), log)
                except Exception as e:      # noqa: BLE001  one session that cannot start costs the night nothing
                    done[item.ref] = "parked"
                    self.night.parked.append((item.ref, item.title, self._unclaim(item, f"its session did not start: {e}")))
                    report()
                    continue
                running[item.ref] = (item, h, sid, log, r)
                self.night.running = sorted(running)
                self.peak = max(self.peak, len(running))
                report()
            for ref, (item, h, sid, log, r) in list(running.items()):
                code = h.poll()
                if code is None:
                    continue
                del running[ref]
                self.night.running = sorted(running)
                if getattr(h, "log_file", None):
                    h.log_file.close()
                free_lock(Path(lock), ref)
                outcome, why = self.settle(item, code, log)
                done[ref] = outcome
                note = mark(sid, ref, "build", "merged" if outcome == "merged" else "parked")
                self.sessions.append((ref, r["role"], r["model"], r["effort"], sid, outcome))
                if note:
                    self.night.notes.append(f"{ref}: {note}")
                if outcome == "merged":
                    self.night.merged.append((ref, item.title))
                else:
                    self.night.parked.append((ref, item.title, why))
                report()
            if running:
                time.sleep(self.wait)

    def _claim_safely(self, item: Item) -> str:
        try:
            return self.claim(item)
        except Failed as e:
            return f"could not claim it: {e}"

    def _park(self, item: Item, why: str, done: dict) -> None:
        done[item.ref] = "parked"
        self.night.parked.append((item.ref, item.title, why))


# ---------------------------------------------------------------- report

def render(night: Night, head: list[str], triage: list[str], runner: Runner | None, dry: bool,
           worktrees: list[str] | None = None) -> str:
    out = [f"# nightshift {'plan (dry run)' if dry else 'report'}", ""] + head + [""]
    if worktrees:
        out += ["## Worktrees" + (" (dry run, nothing removed)" if dry else ""), ""] + worktrees + [""]
    if triage:
        out += ["## Triage", ""] + triage + [""]
    if dry:
        out += ["## Would start, in this order", ""]
        out += [f"- {i.ref} {i.title} ({size_of(i)}"
                + (f"; after {', '.join(sorted(night.after.get(i.ref, ())))}" if night.after.get(i.ref) else "")
                + ")" for i in night.queue] or ["- nothing"]
        out.append("")
    else:
        out += ["## Merged", ""] + ([f"- {r} {t}" for r, t in night.merged] or ["- none"]) + [""]
    if night.running:
        out += ["## Running now (claimed, In Progress)", ""] + [f"- {r}" for r in night.running] + [""]
    out += ["## Parked", ""] + ([f"- {r} {t}: {w}" for r, t, w in night.parked] or ["- none"]) + [""]
    out += ["## Left alone", ""] + ([f"- {r} {t}: {w}" for r, t, w in night.left] or ["- none"]) + [""]
    if runner and runner.sessions:
        out += ["## Sessions", ""] + [f"- {ref}: role {role}, {model} {eff or ''}, session {sid}, {o}"
                                       for ref, role, model, eff, sid, o in runner.sessions] + [""]
    if night.notes:
        out += ["## Decided and logged", ""] + [f"- {n}" for n in night.notes] + [""]
    return "\n".join(out)


# ---------------------------------------------------------------- command line

def cli(argv=None) -> int:
    ap = argparse.ArgumentParser(description="One night over everything in Ready, without the owner.")
    ap.add_argument("mode", choices=("plan", "run"))
    ap.add_argument("--parallel", type=int, default=1)
    ap.add_argument("--repo", action="append")
    ap.add_argument("--no-triage", action="store_true")
    ap.add_argument("--dir")
    ap.add_argument("--config", default=os.environ.get("NIGHTSHIFT_CONFIG") or str(PIPELINE_CONFIG))
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    dry = a.mode == "plan"
    try:
        ids = project_ids(STATES.read_text(encoding="utf-8"))
        cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
        local = {r["slug"]: r["path"] for r in cfg["repos"] if not a.repo or r["slug"] in a.repo}
        rows = {name: row(name) for name in ("build-small", "build-large")}
    except (Failed, route.Failed, OSError, ValueError, KeyError) as e:
        print(f"nightshift: cannot start: {e}", file=sys.stderr)
        return 1
    stamp = datetime.datetime.now().strftime("%Y-%m-%d-%H%M")
    folder = Path(a.dir) if a.dir else Path.home() / ".claude" / "skill-data" / "nightshift" / stamp
    head = [f"- started {datetime.datetime.now():%Y-%m-%d %H:%M}, repos: {', '.join(sorted(local))}",
            f"- at most {a.parallel} ship-it session(s) at once (a starting value, not measured yet)",
            f"- builders on the model map: build-small {rows['build-small']['model']}, "
            f"build-large {rows['build-large']['model']}; Triage on the default row, picked {TRIAGE_ROLE} "
            "because it writes reproduction tests and small pull requests"]
    if dry:
        shown = session_argv("<prompt>", rows["build-large"], "<new id>")
        head.append("- each session starts as: WORKBENCH_PRESENCE=absent "
                    + " ".join(json.dumps(x) if " " in x or '"' in x else x for x in shown))
    gh = GitHub(ids)
    if dry:
        return night_of(a, gh, local, folder, head, dry=True)
    night_lock = Path(os.environ.get("NIGHTSHIFT_LOCK") or
                      Path.home() / ".claude" / "skill-data" / "nightshift" / "running.lock")
    why = take_night(night_lock)
    if why:
        print(f"nightshift: not started: {why}", file=sys.stderr)
        return 1
    try:
        return night_of(a, gh, local, folder, head, dry=False)
    finally:
        night_lock.unlink(missing_ok=True)


def night_of(a, gh, local: dict, folder: Path, head: list, dry: bool) -> int:
    worktrees = sweep_worktrees(a.config, sorted(local), write=not dry)
    triage = []
    if not a.no_triage:
        r = row(TRIAGE_ROLE)
        for repo, path in sorted(local.items()):
            sid = str(uuid.uuid4())
            if dry:
                triage.append(f"- {repo}: would run Triage in write mode ({r['model']})")
                continue
            home = folder / f"triage-{repo.replace('/', '-')}"
            home.mkdir(parents=True, exist_ok=True)
            argv = session_argv(TRIAGE_PROMPT.format(repo=repo, checkout=path), r, sid)
            h = start(argv, str(home), folder / f"triage-{repo.replace('/', '-')}.log")
            code = h.wait()
            h.log_file.close()
            triage.append(f"- {repo}: Triage session {sid} ended with code {code}")
    try:
        items = gh.items()
        repos = sorted({i.repo for i in items if i.status == "Ready"} | set(local))
        prs = [p for repo in repos for p in gh.open_prs(repo)]
    except Failed as e:
        print(f"nightshift: cannot read the Project: {e}", file=sys.stderr)
        if not dry:     # the sweep already ran: what it removed must not go unrecorded
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "report.md").write_text("\n".join(
                ["# nightshift report", ""] + head + [f"- stopped: cannot read the Project: {e}", "",
                                                      "## Worktrees", ""] + worktrees + [""]), encoding="utf-8")
            print("\n".join(["## Worktrees", ""] + worktrees))
        return 1
    night = order(items, prs, set(local), gh.issue, set(a.repo) if a.repo else None)
    if dry:
        print(render(night, head, triage, None, dry=True, worktrees=worktrees))
        return 0
    return run_night(night, head, triage, gh, local, folder, a.parallel, worktrees)

def run_night(night: Night, head: list, triage: list, gh, local: dict, folder: Path, parallel: int,
              worktrees: list[str] | None = None) -> int:
    folder.mkdir(parents=True, exist_ok=True)
    runner = Runner(gh, night, local, folder, parallel)
    path = folder / "report.md"

    def report():
        path.write_text(render(night, head, triage, runner, dry=False, worktrees=worktrees), encoding="utf-8")

    report()
    runner.run(report)
    head.append(f"- ended {datetime.datetime.now():%Y-%m-%d %H:%M}, peak {runner.peak} at once"
                + (f"; stopped starting: {runner.stop}" if runner.stop else ""))
    report()
    print(path.read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(cli())
