Open this when the work needs several pull requests, or touchpoints with the owner along the way. One small fix that runs while the owner is away is `SKILL.md` alone. `SKILL.md` still holds for each pull request.

You hold `role: orchestrate`: you cut the work, start the agents that hold the other roles and merge their results. You do not build a slice, and you check no work yourself.

## Before the build

**The plan against today.** Check the plan's repo, scope and done-when against the repo now. Park the part that needs a new choice.

**Touchpoints.** The plan names what only the owner can do, such as a login or an install with admin rights.

- Put it all to the owner once, before the build: what they do now, and the few named points later.
- If a later point cannot be avoided, build up to it, meet the owner there, build on.
- Between touchpoints nothing waits for the owner. Anything unplanned that needs them is parked.
- A parked piece must be decidable from your report alone: the question, your pick, the evidence, the risk.
- Ask with the question tool, with the context inside the options. Name nothing bare: an issue, a part or a tool comes with what it is and what each answer changes.

**Slices.** Before starting builders, weigh:

- what depends on what: shared files, names and interfaces, shared data, the order of releases
- what can therefore run in parallel and what one after another
- what the machine can take while it stays usable for the owner
- what the usage limits allow

A slice is hours of builder work. Keep every fresh builder under about 300k tokens of context.

**Budget.** Read the usage limits of every provider the model map uses fresh, and again before each new wave: most big runs hit a limit midway.

- State how the work fits and how many builders run at once.
- Full test suites, document builds and calls to another provider through `route` go one at a time.
- At a limit, set one wake-up at the reset for everything that waits, and say so.
- Start everything on its role's row of the model map, with its model and effort set. Nothing inherits yours. Agents with a fixed model keep theirs.
- Builders: `role: build-small` for a Small, two-way slice, `role: build-large` for a Large or one-way one (Effort scaling in `SKILL.md`). A task no row covers takes the map's default row.

**One of several.** An agent holding `role: orchestrate` that another session started takes progress, budget and keep-awake from that session's brief. That session also grants what all share: full test runs and the allowance of `role: review` calls.

**Live use.** A slice that changes what the owner or a scheduled job uses every day says when it lands: alongside daily use, in a window, or first.

- A window covers whole slices: pause the jobs it touches, announce open and close, resume.
- A deadline pauses a job. It never skips the plan.
- A scheduled run goes the old way or the new way, never both.

## During the build

**Builders.** Each is a fresh agent in its own worktree. Tell it the plan's path, its slice, the files it owns, its pass criteria, and the path of the file with the run's rules. It loads `ship-it` and carries its slice to the merge on its own. Findings do not come to you. A stuck builder gets one change before the next try: more context, another model, or a smaller slice.

- Give it more than its piece only where the piece cannot work without it. If that changes a check or what a person outside sees, its brief carries the exact question for `role: review` and says the pull request stays open while the question is.

**Order between sessions.** A piece that waits for another session's merge starts when the merge is on GitHub. A message to a session at work is queued, not confirmed as read. Until then, go on with a free piece.

**Your session.** Open no pull request from it, also as one of several: the app archives a session when its pull request merges. Do yourself only what takes a few steps. Read reports and the failing part, not whole logs and diffs.

**Progress.** Keep a list outside the repo, unless your brief says another session keeps it, at the path your brief names, by default `~/.claude/skill-data/ship-it/<run>.md`, not in the plan file: a skill repo's main folder is a read-only copy. Each slice, its state, its pull request, what it waits for. Update it after every merge. A fresh session picks up from it, checked against GitHub so nothing starts twice.

**Updates.** After every merged slice, at a touchpoint, a full stop, a phase end, and when done. Phone-sized: now, next, who waits for whom (slices, and the owner), overall. No event notes.

**Unattended.** The app opens sessions only in a turn the owner started.

- So every role holder and the next phase are fresh agents in their own worktrees.
- A scheduled task opens the next window: check that it is registered.
- Have the app keep the machine awake for the run, then release it.
- Work the gate passes merges within run rules. Parked pieces form one list for the next touchpoint.

## Phase end

**Report.** Send the full report as a session message to whoever started you. The relay cuts other messages at 400 characters. Say what merged, what is parked, what `merge.py` flagged, what is not checked, and what the plan fixed too early or missed. Archive your build session.

**Next phase.** It starts when the phase's done-when is met, its last pull request is merged and its report is sent. If the plan shows it as approved, start it in a fresh session and say so in one line, unasked.
