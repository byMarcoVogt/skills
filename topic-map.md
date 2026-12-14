# Topic map

Each topic with the one file that owns it, and the slice that owns the row while the Workbench roadmap is built. A topic already here is changed in its file and pointed to from elsewhere; a new topic adds a row. Paths are in this repo unless marked otherwise; `ship-it` and `plan-it` live in `skills/` here since phase B1. A path marked planned does not exist yet; the owner who creates it corrects the row.

| Topic | Owning file | Owner |
|---|---|---|
| Shared header schema (Intent, Acceptance Criteria, Size, Dependencies) | `process/header.md` | A1 |
| States (Status, Item type fields, closed reasons), the GitHub Project (number, link, workflows) | `process/states.md` | A1 |
| Issue form | `.github/ISSUE_TEMPLATE/work-item.yml`, same file in the owner's private repo | A1 |
| Model map, role definitions, fixed role form | `model-map.md` | B3 |
| Principles (each one, One Home included) | `PRINCIPLES.md` | B3 |
| Layers: which rule goes where, how Overrides work | `PRINCIPLES.md` (Layers) | B3 |
| Repo facts and Override lines | each repo's `AGENTS.md`; global rules in `~/.claude/AGENTS.md` | B3 |
| Topic map itself | `topic-map.md` | B3 |
| Effort table, door list, how a pull request declares Size and Door | `skills/ship-it/SKILL.md` (Effort scaling) | A2 |
| Review rules for the builder (who reviews, judging findings) | `skills/ship-it/SKILL.md` (Review) | A2 |
| Reviewer reference: Review Design, Review Lenses (One Home and Accidental Constraint included), plan review criteria | `skills/ship-it/review.md` | A2 |
| Gate rules (which evidence a pull request needs, one-way paths, steering files, model map role changes) | `.github/pipeline/rules.py`, called by `gate.py`; described for builders in `skills/ship-it/checks.md` | A2 |
| Guard: live copy vs worktrees | `.github/pipeline/git_guard.py` | G43 (issue 43, after A2) |
| Worktree lifecycle (where a worktree is made, when the sweep removes it) | `.github/pipeline/worktree.py` (the rules at the top) | issue 113 |
| Triage contract (input, output, verdicts, Status seam) | `skills/triage/SKILL.md` | A3 |
| Nightshift contract | `skills/nightshift/nightshift.py` (the contract at the top) | A4 |
| Run Log fields, helper contract | `tools/run-log/runlog.py` (contract at the top) | A5 |
| route contract (input, output) | `skills/route/route.py` (the contract at the top) | B1a |
| route capability profile (what a receiver may do, per provider) | `skills/route/route.py` (`PROFILE`) | B1a |
| Rule log, rule lifecycle (Notiert, Einstieg, Eskalation, Abbau), Enforcement Ladder stages | `retro/SKILL.md`; the log's format and the lifecycle's starting values in `retro/scripts/rulelog.py` (contract at the top); the log itself in `rule-log/rule-log.jsonl` (planned: created by retro's first run); all in the owner's private repo | A6 |
| Pipeline counts beside the cost (observability), its warning signs and their starting values | `cost-dashboard/scripts/pipeline.py` in the owner's private repo (contract at the top) | A6 |
| Repo layout (`skills/<name>/` here, flat `<name>/` in the private repo), and how the pipeline reads both | `.github/pipeline/rules.py` (`skill_dir`), described in `.github/pipeline/README.md` | B1 |
| Plugin manifest and marketplace (what installs from the Workbench, the skills and the mods) | `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json` (lists the skills plugin and each mod) | B1 |
| A mod's own manifest | `mods/<mod>/.claude-plugin/plugin.json` | B1 |
| Snippet proposal | a plan in the owner's private repo (planned) | B5 |
| Eval proposal | a plan in the owner's private repo (planned) | B4 |
