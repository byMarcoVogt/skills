# Principles

Not a step in the process, but rules that hold everywhere. Written down once, here; skills, rules files and plans name a principle by its name and point to this file, they do not restate it.

## Skills

**Skills have to change faster than models.** Every skill is a hypothesis that the model cannot do this on its own yet. Instructions written for earlier models become dead weight, or even gate what newer models could do.

**A skill earns its place only if work goes worse without it.** Real use is the primary evidence. A trial runs one ablation or variant of a skill through a window of real work, then keeps it, rebuilds only what went missing, or retires the skill. The trial is written down before it starts: what should go worse or better, and over how many sessions. Afterwards those sessions are compared with recent ones on how often a person had to step in (correct or re-explain). Switching back during the trial settles it.

**A skill is valuable real estate.** Each word has to carry meaning and invoke the right behaviour. Each `SKILL.md` records its size in bytes at its last major release in `metadata.benchmark`; lines do not count, so formatting for readers stays free.

- Minor versions stay at or under it.
- To add, condense first or cut what is no longer needed.
- What became deterministic leaves the text and moves into code or hooks.
- Only a new major version resets it, ideally after a trial. Example: one such reset replaced a 106-line skill-writer with 17 lines.

**Composable Skills.** A skill is self-contained and has a fixed contract (input and output, stated once at the top of its file), whoever calls it. Callers name the skill and never restate its steps. Where: `ship-it`, Triage, the Run Log helper.

## Process

**Effort Scaling.** Effort follows the size of the work and its blast radius: stages before the build, the number of reviewers. Which model does a job follows the kind of job, in `model-map.md`, not the size.

**Ex-ante Criteria.** Criteria are fixed before the result exists. Where: the Definition of Done, audits, reviews against pass criteria. Changing them afterwards takes an amendment with a reason.

**YAGNI, Rule of Three.** Nothing built in advance; abstract only the third time. Where: rubrics, evals, new rules, new rows in `model-map.md`. When a prose rule is born and retired follows its own lifecycle, owned by `retro` (see `topic-map.md`).

**Event over Time.** Triggers hang on events, not on the calendar. Where: retro and report. Exception: a timeout.

**Observability.** Every run leaves structured telemetry. Where: the Run Log in each skill, the logging helper, the report in retro.

## Text and terms

**Canonical Terms.** Use the usual technical term, in prose and in code. When a person uses an unusual term, the agent names the established one once and keeps to it. Before any new schema, the agent proposes the names. Where: `AGENTS.md`, names in a schema, field names in a log.

**Source and View.** A file is written for whoever works with it; for a person, a view is generated from it. Where: skills read through `explain-it-to-me`, the pull request summary, the run report.

**One Home.** Every topic lives in exactly one file; everywhere else points to it. `topic-map.md` lists each topic with its owning file. A rule goes to the highest layer that can enforce it (code before prose), never into two.
