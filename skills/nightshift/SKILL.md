---
name: nightshift
description: "Use when everything in Ready should be built in one unattended night: Triage per repo, then ship-it per item in the order of their Dependencies, parking what cannot go on, ending with a report. Started headless by its launcher (nightshift.py run), or shown first as a dry run (nightshift.py plan). Not for one item: that is ship-it alone."
metadata:
  version: "0.1.0"
---

# nightshift

A thin run over the Project's Ready column (the board's Orchestration path: no own path, it takes everything in Ready). It decides nothing a skill already decides: Triage sorts, `ship-it` builds and checks, the Project holds the state (`process/states.md`). nightshift only orders, starts, parks and reports.

Its input and output, and every step it takes, are in the contract at the top of `nightshift.py` beside this file. Callers name this skill and run the script; they never restate its steps.

## Start it

- Look first: `python nightshift.py plan`. It prints the night as it would run, the queue in start order, what it would park and why, and the command each session gets. It starts nothing and writes nothing.
- Run it headless: `python nightshift.py run`, from a terminal or a scheduled task, never from inside a session that waits on it. Its report is `report.md` in the night's folder, rewritten after every start and every end, so a night that breaks off still leaves one, with the items it had claimed and was still running. One night runs at a time on a machine: a second `run` while one is running stops at once.
- `--parallel N` sets how many `ship-it` sessions run at once. The default is 1: the concurrency limit is not measured yet (the board: measure first, when the machine starts to struggle). The report shows the peak, how many ran at once; whether the machine stayed usable at that peak is the owner's to say, so a night with `--parallel 2` and his word on it is that measurement.

## The Presence Flag

Whether the owner is in the loop is never guessed by a model. The launcher marks every session it starts as absent:

- the environment variable `WORKBENCH_PRESENCE=absent`
- the question tool switched off (`--disallowedTools AskUserQuestion`)
- the output style set to `default`, so the Learning style's `TODO(human)` pauses are off for that session
- one line of system prompt that says the owner is absent

Absent switches off everything that waits for the owner: no question, no panel, no `TODO(human)`, no pause for input, and no learning step. What only the owner can decide is parked as `ship-it` says (a comment and the label `needs-you`), and the night goes on (Park and Continue, Management by Exception). A skill that would wait for the owner reads `WORKBENCH_PRESENCE` first; without the variable the owner may be there. This section is the flag's one home.

## What nightshift parks, and what it leaves alone

- **Left alone, never started:** an item already In Progress or In Review, an item with an open pull request (one that closes or names it), an item that is not an issue. A second night started while an item is In Progress does not start it again; the claim right before each start reads the Project again.
- **Parked before the start:** a header without a readable Dependencies field (`none` when nothing), a dependency that is neither Done nor in tonight's queue, a dependency closed as not planned, a cycle, a repo with no checkout on this machine, and everything that depends on a parked item.
- **Parked after its claim:** an item whose session did not start, or ended without a merge. If `ship-it` parked it, its reason is on the issue; otherwise nightshift comments, adds `needs-you` and leaves the Status as it is. To build it again, the owner sets it back to Ready and removes `needs-you`.
- **Stopped:** a session that hit a usage limit stops new starts; the rest of the queue is parked with that reason.

Decisions nightshift takes itself are logged in the report (Decide and Log): Triage runs on the map's default row, with the pick and why. Each session starts in its own empty folder in the night's folder, never in a repo's checkout: it makes its worktree from the checkout its prompt names (Isolation).

## Not built yet

- Batching several small items into one build or one check: each item gets its own `ship-it`.
- `retro` after the night: it is started by the owner only (the plan's decision), so the report is where the night ends.
- File Ownership between parallel items: two items that touch the same files merge one after the other, and the second catches up as `checks.md` says.
