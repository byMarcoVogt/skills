---
intent: "Let the route guard allow a headless Claude run (`claude -p`) inside one folder the owner names for a spike, so a spike can test hooks in a real subagent run, while every other direct start stays refused."
acceptance_criteria:
  - "Unit test: with ROUTE_GUARD_SPIKE_DIR unset, `cd <any folder> && claude -p hi` is refused, as today."
  - "Unit test: with ROUTE_GUARD_SPIKE_DIR set to folder S, `cd S/p1 && claude -p hi` (Bash) and `Set-Location S/p1; claude -p hi` (PowerShell) pass, and `claude -p hi` passes when the hook's cwd lies under S and the command changes no directory."
  - "Unit test: with ROUTE_GUARD_SPIKE_DIR set to S, each of these is still refused: the run outside S (cwd elsewhere, no cd), `cd S/../other && claude -p hi`, `cd S && cd .. && claude -p hi`, a folder that only starts with the same letters as S (S-evil), `--add-dir`, `--dangerously-skip-permissions`, `--permission-mode bypassPermissions`, a Codex call and route's Codex home inside S, a Claude start without print mode, a cd into a folder that does not exist (`cd S/gone; claude -p hi`), and a junction or link inside S that leads out of it."
  - "Unit test: a value of ROUTE_GUARD_SPIKE_DIR written into the command itself (`ROUTE_GUARD_SPIKE_DIR=S claude -p hi`) does not open the exception; only the hook's own environment counts."
  - "Unit test: the same folder given in Windows form (C:\\x\\spikes) and in Git Bash form (/c/x/spikes) both match, case ignored."
  - "All tests in skills/route/tests pass."
  - "route's SKILL.md and README.md say in one place how to open and close the exception."
size: Large
dependencies: none
---

# Route guard: a spike folder for headless Claude runs

## What we want and why

The route guard refuses every direct start of the Claude command line, so all model calls go through route and leave a record. A spike sometimes has to test Claude Code itself, for example whether a PreToolUse hook in a subagent sees the field `agent_type`. That needs a real `claude -p` run in a throwaway project with its own hook, which route cannot do (route's Claude calls only read, and never load a project's hooks). The owner decided to open a narrow exception in the guard for this, rather than start the run by hand.

Amended after `role: plan-review` (16.12.2026): the run's folder must exist (after a failed `Set-Location`, PowerShell goes on in the old folder), links are resolved, only print mode passes, and closing the exception needs a new session. The third criterion names these cases now.

The exception: a Claude start in print mode (`claude -p`) passes when

1. the hook's own environment names a spike folder in `ROUTE_GUARD_SPIKE_DIR`, and
2. the run's folder lies under it: the target of a single leading `cd`, `Set-Location`, `pushd` or `Push-Location`, or the hook's `cwd` when the command changes no folder, and
3. that folder exists, with junctions and links resolved, and
4. the command changes the folder nowhere else and carries none of `--add-dir`, `--dangerously-skip-permissions`, `bypassPermissions`.

Why this marker: an agent cannot set the hook's environment from a command. Setting it means editing the user's settings or starting Claude Code with it, which the owner does on purpose and which the permission system already watches. A fixed scratch path pattern would let any session open the exception by making a folder of that name in its own scratchpad. The folder rule keeps an open variable from covering normal work in the repos.

## What we do not want

- No exception for Codex and none for route's own Codex home: those stay refused everywhere.
- No exception that is on by default, and no machine-local path in the repo.
- No second route: the spike run is not recorded by route. That is the price the owner accepted.
- No parser for every shell form. A command the rule cannot read plainly is refused.

## What agents may do and what they may not

- Agents may run `claude -p` in the named folder while the variable is set, for a spike the owner asked for.
- Agents may not set, widen or keep the variable themselves, and may not point it at a repo or a home folder.

## What only the owner can do

- Set `ROUTE_GUARD_SPIKE_DIR` (in the user settings' `env` block, or in the shell that starts Claude Code) to the spike folder, and remove it when the spike is done, then start a new session: a running session keeps the value it started with.

## Done-when

As in the frontmatter's acceptance criteria.
