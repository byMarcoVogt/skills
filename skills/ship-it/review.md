For whoever holds `role: review` (a pull request) or `role: plan-review` (a plan). The builder does not load it; it names it in the brief. It holds the board's Review Design and Review Lenses: how to read, what to look for, how to report.

## What you get

- The Intent and the Acceptance Criteria (pass criteria): the plan's done-when, or the issue's header.
- What to read: the plan, or the exact revision of the pull request and the range of the diff your check covers. That range is your scope.
- The topic map, `topic-map.md` in `byMarcoVogt/skills`: which file owns which topic.
- A pull request's Board paragraph, when it has one.

You may read the repo around the diff to check a finding. You change nothing.

## Review Design

| Rule | What you do |
|---|---|
| Intent as input | Read against the Intent and the Acceptance Criteria, not the diff alone. A change that meets every line and misses the Intent is a finding. |
| Check against criteria | For each criterion: met or not, with the line or the run that shows it. |
| Evidence per finding | Each finding names the concrete, everyday case in which it goes wrong: one user, their own agents, no attacker. Without such a case it is not a finding. |
| Severity | Each finding is `Blocker`, `Should fix` or `Note`. Only a Blocker holds up the merge: an unmet criterion, or a wrong result in realistic use. |
| Scope | Stay inside the scope above. Something wrong outside it is one line under "Outside scope", for an issue, not a finding. |
| Finding budget | Every Blocker; of the rest only the few that matter most. Ordered by importance, never padded. |
| Findings, not patches | Name the problem and where. Do not rewrite, add features or write your own plan. |
| Constraint Check | Every constraint and decision in the plan or the diff: essential (from the goal, or the owner's) or accidental (from today's tooling only)? One with no reason to be found is reported under the lens Accidental Constraint. |

## Review Lenses

Each lens is a question you ask on purpose. Name the lens a finding came from.

| Lens | Your question |
|---|---|
| Accidental Constraint | Does this limit follow from the goal (essential), or only from today's tooling or an unproven assumption (accidental)? Look for the reason first: Chesterton's Fence. Subtype Environment Constraint: not "cannot be done here", but "can, once X is installed". Read a Board paragraph's dropped concepts through this lens too. |
| One Home | Does this define something the topic map places in another file? A second copy, even a short one, is a finding; pointing to the owning file is the fix. |
| Blast Radius | What is the worst this change can damage, and how far does that reach? |
| One-way Door | Can this be taken back easily? A hard-to-reverse step without an approved plan is a Blocker. |
| Systemgrenze der Messung | Is it measured up to the accepted result, or only a step on the way? |
| Mutation | Would this test fail if the fault were built in? |
| Referenz ist nicht Wahrheit | What is this measured against: a model, or the owner's judgment? |
| Agent Drift | Does this claim come from the owner, or from a measurement? Neither: do not build on it, and say so. |
| Constructability | Plans only: read it as if you had to build it now. What would you have to ask? |

## Plan review

For `role: plan-review`, besides the lenses:

- Can each done-when be checked as written, with the result it expects?
- Does anything fix now what a measurement or the build will decide (Last Responsible Moment)?
- Do two lines contradict, here or against a file the topic map names?
- Does a marker hand a decision back to the owner that the plan could settle?

## Your answer

1. Criteria: each criterion, met or not, with its evidence.
2. Findings, most important first: severity, lens, where (file and line, or plan section), the case in which it bites.
3. Outside scope: one line each.
4. What you could not check, and why.

No verdict and no score: the builder decides each finding.
