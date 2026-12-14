# Principles

Not a step in the process, but rules that hold everywhere. Written down once, here; skills, rules files and plans name a principle by its name and point to this file, they do not restate it.

## Skills

**Skills have to change faster than models.** Every skill is a hypothesis that the model cannot do this on its own yet. Instructions written for earlier models become dead weight, or even gate what newer models could do.

**A skill earns its place only if work goes worse without it.** Real use is the primary evidence. A trial runs one ablation or variant of a skill through a window of real work, then keeps it, rebuilds what went missing or added value, or retires the skill. The trial is written down before it starts: what should go worse or better, and over how many sessions. Afterwards those sessions are compared with recent ones on how often a person had to step in (correct or re-explain). Switching back during the trial settles it.

**A skill is valuable real estate.** Each word has to carry meaning and invoke the right behaviour. Each `SKILL.md` records its size in bytes at its last major release in `metadata.benchmark`; lines do not count, so formatting for readers stays free.

- Minor versions stay at or under it.
- To add, condense first or cut what is no longer needed.
- What became deterministic leaves the text and moves into code or hooks.
- Only a new major version resets it, ideally after a trial. Example: one such reset replaced a 106-line skill-writer with 17 lines.

**Composable Skills.** A skill is self-contained and has a fixed contract (input and output, stated once at the top of its file), whoever calls it. Callers name the skill and never restate its steps. Where: `ship-it`, Triage, the Run Log helper.

## Process

**Effort Scaling.** Effort follows the size of the work and its blast radius: stages before the build, the number of reviewers. Which model fills a role is decided only in `model-map.md`.

**Ex-ante Criteria.** Criteria are fixed before the result exists. Where: the Definition of Done, audits, reviews against pass criteria. Changing them afterwards takes an amendment with a reason.

**YAGNI, Rule of Three.** Nothing built in advance; abstract only the third time. Where: rubrics, evals, new rules, new rows in `model-map.md`. When a prose rule is born and retired follows its own lifecycle, owned by `retro` (see `topic-map.md`).

**Event over Time.** Triggers hang on events, not on the calendar. Where: retro and report. Exception: a timeout.

**Observability.** Every run leaves structured telemetry. Where: the Run Log in each skill, the logging helper, the report in retro.

## Text and terms

**Canonical Terms.** Use the usual technical term, in prose and in code. When a person uses an unusual term, the agent names the established one once and keeps to it. Before any new schema, the agent proposes the names. Where: prose, names in a schema, field names in a log. A term several files use is defined in one of them and gets a row in `topic-map.md`.

**Source and View.** A file is written for whoever works with it; for a person, a view is generated from it. Where: skills read through `explain-it-to-me`, the pull request summary, the run report.

## Layers

**Convention over Configuration.** One default holds everywhere; a repo deviates only by an Override. So the effort does not grow with the number of repos. Each rule goes to the highest layer that can enforce it (code before prose) and lives in one layer only.

| Layer | What lives there | Scope and loading |
|---|---|---|
| Global `AGENTS.md` (`~/.claude/AGENTS.md`) | A few lines on how the owner works, and the import of the model map | Every session, every project; the global `CLAUDE.md` only imports it |
| Skills | One version per skill | Loaded when needed |
| Project `AGENTS.md` | Facts about the repo: layout, commands, peculiarities | Only in that repo; its `CLAUDE.md` only imports it (`@AGENTS.md`) |
| Project Overrides | A fixed section `## Overrides` in the project's `AGENTS.md`, one line per deviation, each with its reason. Example: no auto-merge in this repo | Skills read it first; without a line the default holds. Added only after a concrete incident, never in advance |
| Memory (still a proposal) | Only what was learned, as `retro` proposes it | Always loaded, so kept lean |
| Checks and hooks | Rules a script can enforce | Checks in the project repo; a hook that guards the machine itself (such as the live-copy guard) may be global |

## One home

**One Home.** Every topic lives in exactly one file; everywhere else points to it. `topic-map.md` lists each topic with its owning file. Which layer a rule belongs to: Layers above.
