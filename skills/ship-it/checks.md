Read this before your first push. It lists the commands, then every check that can stop you and what to do instead. A check does not argue: do what it says, or park the piece.

`P` is `.github/pipeline` in your local clone of the Workbench (the pipeline config, `~/.claude/skill-pipeline.json`, names the clones). `R` is the repo as `owner/name`, `N` the pull request number.

## The way through

1. **Worktree.** `python P/worktree.py new <repo> <branch>`. It makes `<worktrees>/<repo>/<branch>` from freshly fetched `origin/main` (`<worktrees>` is the worktrees folder the pipeline config names) and prints its path. Work only there and run every command from there. To catch up, merge `origin/main` into your branch. You leave the worktree when you are done: `worktree.py sweep --write`, which nightshift runs at its start, removes the finished ones by the rules at the top of `worktree.py`.
2. **Pull request.** Push the branch and open it with `gh pr create --title "fix: ..." --body-file body.md`. The title starts with `fix: `, `feat: ` or `feat!: ` (a change that breaks what worked before). Add a line `Plan: <path>` when there is a plan, so the checks read the right one. Add the two lines `Size: Small` or `Size: Large`, and `Door: two-way` or `Door: one-way`, as `SKILL.md` (Effort scaling) says; the gate reads them. The body names each pass criterion with its check and the result.
3. **Evidence.** The agent that ran the check posts it. Every entry starts with `python P/evidence.py --repo R --pr N --commit <full id of the commit it read>`, then:
   - review through route: `--kind review --result done --file report.md --route-run <id>`. The run id is in route's answer.
   - review by an agent (the map's backup): `--kind review --result done --file report.md --model <id> --effort <level>`
   - QA: `--kind qa --result pass` or `--result fail`, with `--file report.md --model <id> --effort <level>`
   - no QA: the builder posts `--kind qa --result skipped --reason "<one sentence>" --model <id> --effort <level>`, with no file
   - Model and effort are what the agent was started with. Write `unknown` where you cannot tell.
4. **Look.** `python P/gate.py pr --repo R --pr N` shows what the gate says, without writing anything.
5. **Merge.** `python P/merge.py --repo R --pr N`. It waits for green, merges, waits for the release tag and updates the live copy on this machine. In a repo without a gate it merges once every check and status on the head commit is green. It refuses when one is red, still running after the wait, or when none has reported. There is no tag to wait for, and it only fetches the live copy, because the owner keeps edits there. So in such a repo the merge on `main` is done, as `SKILL.md` says. A live copy that is not next to the skill repos is given with `--live <folder>`. If it breaks off, read the pull request's state before you try again: it may already be merged.
6. **Undo.** `python P/undo.py <skill>` goes back one version.

## What can stop you

**On GitHub (the gate).** It runs from `main`, so a pull request cannot change its own judge.

- Title without `fix: `, `feat: ` or `feat!: `. Do: `gh pr edit N --title "..."`.
- More than one skill folder in one pull request. Do: split it, one pull request per skill.
- The version does not fit the title. Do: run `bump.py` again with the title as it is now, and commit.
- No review entry for the current content, when one is needed. It is needed unless the body declares `Size: Small` and `Door: two-way` and nothing in the pull request lies under `.github/` or changes who fills a role in `model-map.md` (a role's Use or If unavailable cell, a role added or removed, or the table broken): both are one-way whatever the body says. Evidence counts for the pull request's files as they are: a change to any of them voids both the review and the QA entry, a merge of `main` that leaves them alone does not. Do: the review if there was none yet. After a fix, a short review of the changed lines. Never change the declaration to get past this.
- No QA entry for the current content. Do: `role: qa` on it, or the builder posts the reason QA was left out.
- A QA fail. It stands until the content is new. Do: fix, then `role: qa` on the new content.

**On push (local hook).**

- A key or token in the commits. Nothing was pushed. Do: take it out of every commit on the branch, not only the last one.
- A changed skill without its new version. Do: `bump.py`, commit, then push.

**The command guard (a Claude Code hook).** It acts in the live copies of the pipeline repos and in their worktrees.

- Commit or push to `main`. Do: a branch in a worktree.
- `--force`. Do: `--force-with-lease`, on your own branch only.
- `--no-verify`, or changing `core.hooksPath`. Do: fix what the hook said.
- Pushing tags, `gh release`. Tags come from the release workflow after a merge.
- `gh pr merge`. Do: `merge.py`.
- Editing files or running a changing git command in a live copy. The guard lets its `plans/` folder through, but agents write a plan in a worktree too, like any other file. Do: the same change in a worktree.
- Editing a linked skill folder under `~/.claude/skills/`. It is a link onto `main`. Do: change it in a worktree, and `merge.py` brings it live.
- Deleting or moving a live skill folder or its link. That is the owner's call: park it.
- Branch protection, statuses, secrets, repo settings, workflows on or off, remotes. These are the owner's: park it.

The guard reads the command text. Text after `--title`, `--body` and `-m` is not read, but text in other arguments is. Put long text in a file and pass `--body-file` or `-F`.

## What no check sees

The gate sees that the entries it asks for exist. It cannot see who ran them, whether they really ran, or whether the pass criteria hold. That part is on you, as `SKILL.md` says.

A check that refuses wrongly is not a review and not a pass. Do not work around it. Park the piece, and open an issue in the Workbench with the command and the refusal.

## Not built yet

This page describes the pipeline as it should be. Until these changes are in, today differs:

- The version is still written by hand: run `python P/bump.py --title "fix: ..."` before your first push.
- A later evidence entry replaces an earlier one, also a fail. Do not use that: a fail stands until the content is new.
- No pipeline tests run on GitHub. Run `python -m unittest discover -s .github/pipeline/tests` yourself for a change under `.github/pipeline`.
- `undo.py` goes back one skill version only. In a repo without skills, revert the merge.
- The guard also acts in worktrees of other projects under the same folder.
- The gate asks for evidence only when a skill folder, `.github/` or a steering file changes (`model-map.md`, `AGENTS.md`, `PRINCIPLES.md`, `topic-map.md` at the repo's root, `process/`), in any repo the gate judges. Other changes pass without it.
- The gate reads Size and Door from the pull request's body, not yet from the item's Project fields.
- The gate does not start on its own when a pull request opens or its body changes (issue 65 in the Workbench: GitHub's default Actions policy for public repositories blocks `pull_request_target` until the owner sets a repository policy): its statuses appear after the next comment, for example an evidence entry. After you change the body, post a comment, and read `gate.py pr` before `merge.py`: an older green status may still stand.
- In a live copy the guard stops the Edit tool and most git commands. `git pull`, `git tag`, `git config` and writes from the shell still pass. Do not use that.
- The scan for keys on push runs only where gitleaks is installed, and only in the two skill repos.
- A revert of a merge in a skill repo fails the version check until `bump.py` has run on it.
