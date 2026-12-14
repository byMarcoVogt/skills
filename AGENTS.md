# AGENTS.md

Public Agent Skills for Claude Code and Codex, and the pipeline that ships them. Facts about this repo only; how the work runs lives in the files below, each the one home of its topic.

- `PRINCIPLES.md`: the principles every skill, rule and plan follows.
- `model-map.md`: which model fills which role. Skills name a role (`role: review`), never a model or an effort, save the one exception the map names (a model as the thing measured or priced).
- `topic-map.md`: each topic with the one file that owns it. Before adding a rule or a definition, look it up there.

## Repo facts

- Each skill is a folder in `skills/` with a `SKILL.md` and a version in `metadata.version`; a skill people install on their own also has a `README.md`. `.claude-plugin/` holds the plugin manifest and the marketplace.
- `.github/pipeline/` holds the merge pipeline (Python 3, standard library), among others `gate.py`, `evidence.py`, `merge.py`, `bump.py`, `undo.py`, the command guard `git_guard.py`, and its tests. `.github/workflows/` runs the gate and the release; another repo calls these workflows at `@main`, so a change here changes it too.
- Tests: `python -m unittest discover -s .github/pipeline/tests`.
- Changes ship through the `ship-it` skill; its `checks.md` lists every check that can stop a pull request.
- Public repo: no private data (names, contact details, transcripts, machine-local paths beyond the pipeline's own defaults).

## Overrides

How this section works: Layers in `PRINCIPLES.md`.

None yet.
