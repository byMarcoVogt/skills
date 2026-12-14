# Model map

Which model fills which role, at which effort, and what happens when it is not available. The one home for that question: no skill names a model or an effort, skills name a role and this file fills it. One exception (the owner, 14.12.2026): a skill may name a model where the model is what it measures or prices, as `cost-dashboard` does (also when it runs as observability), never to say who does the work. Rows confirmed by the owner on 14.12.2026; agents propose changes in a pull request, the owner approves them.

| Role | Does | Does not | Use | Effort | If unavailable |
|---|---|---|---|---|---|
| orchestrate | Cuts work into slices, starts the agents that hold the other roles, merges their results, picks for the default row and escalates | Build a slice itself, or check any work | opus-5.5 | medium | sonnet-5.5 medium |
| build-large | Builds a Large item or any one-way change, from its approved plan to a merged pull request | Check its own work, or build without an approved plan | opus-5.5 | medium | sonnet-5.5 medium |
| build-small | Builds a Small, two-way item from its issue to a merged pull request | Take on Large or one-way work, or check its own work | sonnet-5.5 | medium | opus-5.5 medium |
| plan-review | Static verification of a plan before the build: reads it against its criteria, returns findings with the case where each bites | Review a diff, run anything, or rewrite the plan | gpt-6.2-sol | medium | opus-5.5 medium, not the builder |
| review | Static verification of a pull request: reads the diff and the pass criteria, returns findings with the case where each bites | Run the artifact, review a plan, or patch the code | gpt-6.2-sol | medium | opus-5.5 medium, not the builder |
| qa | Dynamic verification as a fresh Claude agent with tools to run the artifact (a subagent or a fresh session; not a `route` call, whose Claude calls only read) that knows nothing of the build: runs the final state, checks each pass criterion with its own cases and evidence | Read the diff as its main source, or fix what it finds | opus-5.5 | medium | sonnet-5.5 medium |
| bulk-read | Reads, searches and summarises many files or pages, and returns findings with their paths | Decide, judge quality, or edit | sonnet-5.5 | medium | opus-5.5 medium |
| (default) | Any task outside the rows above | Stay a default for good: a pick that recurs a third time becomes its own row | orchestrator picks among the rows above | medium | park, tell Marco |

## How to read it

- **Use, Effort, If unavailable.** `route` reads them: a call with `--role review` takes Use and Effort from that row; a model or effort given on the call wins. When the call does not end `ok`, the caller takes the If unavailable cell; when that fails too, the item parks and the orchestrator escalates.
- **Default row.** The orchestrating model picks a model and calls it by name at the row's effort: as a subagent or a fresh session when the task must write or run something, or through `route send --model <pick> --effort medium --brief <file>` for a read (never `--role "(default)"`), and the pull request or log names the pick and why. A pick that recurs a third time (Rule of Three, see `PRINCIPLES.md`) becomes its own row.
- **Verify is the umbrella, not a role.** Verification has two roles: `role: review` and `role: plan-review` read (static), `role: qa` runs (dynamic). When review and QA disagree, QA's run wins.

## Roles are jobs, not agents

- One agent may hold several roles at once; the effort table in `ship-it` decides which roles combine for which work. The map never forces one model call per role.
- An agent holding several roles runs on the row of the most demanding among them: a role that runs the artifact (`qa`) or builds beats one that only reads, and `build-large` beats `build-small`.
- The builder never holds a checking role (`plan-review`, `review`, `qa`) on its own work.
- A one-way change gets its review from the other model family when that family is available. When it is not, the row's backup runs, and the pull request names model and effort and says the other family was unavailable (the owner's rule of 14.12.2026).

## The fixed form

In skill and reference files a role is written as `role: <name>` in code format, for example `role: review`. The same word in its everyday sense ("review the plan") is rephrased or plainly not a role. A command-line literal such as `--role review` or `--kind review` stays as it is.
