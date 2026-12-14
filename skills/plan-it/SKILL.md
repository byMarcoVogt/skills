---
name: plan-it
description: "Use when a plan is asked for, a choice is the owner's, or a build is too big or risky to start from an issue. A small clear fix needs no plan: ship-it. Many plans across sessions: nightshift."
metadata:
  version: "0.5.1"
---

Write the plan that `ship-it` builds from. A fresh session must be able to build from it without this conversation. Its size follows the work: a few lines for a clear change, a page for a big build.

Whether work needs a plan is decided by the effort table in `ship-it` (Effort scaling): Large work, or any one-way door, gets one. A plan is for a choice that is the owner's, or a build too big or risky for an issue. A small clear fix needs no plan: say so, name `ship-it`. Many plans across sessions are `nightshift`.

A plan says:

- what we want and why
- what we do not want
- what agents may do and what they may not
- what only the owner can do
- done-when

Write the plan in Markdown. Save it in `plans/` of the repo it will be built in. It starts with the shared header as YAML frontmatter: the four fields of `process/header.md` in `byMarcoVogt/skills`, with that file's keys, order and values, and nothing else in the frontmatter. Its done-when are the header's Acceptance Criteria. Each plan gets one tracking issue that links to its file, as `process/states.md` there says. In a skill repo the main folder is a read-only copy: write it in a worktree and merge by pull request, as an untracked file there blocks its next update. Name the repo and check `ship-it` can build there. The owner reads it as an `explain-it-to-me` page: the plan stays the builder's text, reasons and sources stand beside it.

Before writing, settle what you can without the owner. What the files answer is looked up. Where a measurement, sample or prototype can decide or strongly sway a choice, run it now and write down the result. Ask the owner only what no run settles.

What went wrong in past plans:

- **Questions on top, all at once.** Only what the owner has to choose. Leave to the builder what builders can settle better. One panel, each question with options and a recommendation, so "yes to all" is a full answer.
- **Nothing bare.** Each question stands alone: an issue, part or tool it names comes with what it is and what each answer changes for the owner, not a number or name alone.
- **Nothing a measurement will decide.** What only the build can measure is written as "decided after X", with the options and what applies until then.
- **Done-when is closed.** Each one names a check and the result expected, the same for whoever builds and whoever checks. "Works reliably" is not one.
- **No how.** No steps, order, slices, models or time estimates: those are `ship-it`'s. A step goes in only where the order itself is the decision.

Before the plan goes to the owner, `role: plan-review` reads it once, through `route` (`--role plan-review`), not blind, so it can check the plan against the repo. The brief gives the plan's path and names `review.md` in the `ship-it` skill's folder with its full path, which holds the criteria and the lenses. When the call does not end `ok`, the model map decides what runs instead. More agents only to explore, never to check: where the way to the goal is open, several may each draft a plan and one merges them (Diverge-Converge Planning).

Fix what would stop or mislead a builder. Every review finds something. An edge case without a realistic case stays out.

**While the owner is away,** a plan is built without the owner's read when the owner's go for that run named its piece and what its plan has to settle. Its top says which piece of the go it belongs to and what it may settle. A choice only the owner can make, or anything beyond the go, keeps it an open pull request and stops its piece. It is not "a plan the owner approved" for rewording rule texts. `role: plan-review` reads it.
