# AGENTS.md

Public Agent Skills for Claude Code and Codex, and the pipeline that ships them. Facts about this repo only; how the work runs lives in the files below, each the one home of its topic.

- `PRINCIPLES.md`: the principles every skill, rule and plan follows.
- `model-map.md`: which model fills which role. Skills name a role (`role: review`), never a model or an effort.
- `topic-map.md`: each topic with the one file that owns it. Before adding a rule or a definition, look it up there.

## Repo facts

- Each skill is a top-level folder with a `SKILL.md`, its own `README.md` and a version in `metadata.version`.
- `.github/pipeline/` holds the merge pipeline (Python 3, standard library): `gate.py`, `evidence.py`, `merge.py`, `bump.py`, `undo.py`, the command guard `git_guard.py` and its tests. `.github/workflows/` runs the gate and the release; another repo calls these workflows at `@main`, so a change here changes it too.
- Tests: `python -m unittest discover -s .github/pipeline/tests`.
- Ship through `ship-it`: one skill folder per pull request, titles start with `fix: `, `feat: ` or `feat!: `, never `gh pr merge` (use `merge.py`).
- Public repo: no private data (names, contact details, transcripts, machine-local paths beyond the pipeline's own defaults).

## Overrides

Deviations from the defaults that skills and the global rules set. Skills read this section first; without a line here, the default holds. A line is added only after a concrete incident, never in advance, and each carries its reason.

None yet.
