# States

The board's Workflow als State Machine and its Source of Truth, one GitHub Project. Every work item, issue or plan, has exactly one state: its Status in one GitHub Project over both repos (`byMarcoVogt/workbench` and `byMarcoVogt/skills-private`). The skills are only the moves between states. Small work, Large work and a night of many items are not three pipelines but three paths through the same row. Nothing reacts on its own: each skill asks the Project for what lies in its state.

This file is the one home of the states. The Project is the one list, the Single Source of Truth: no second editable list, label or file beside it says what state an item is in.

## Status

| Status | Means | Moved in by |
|---|---|---|
| Backlog | New, not yet sorted. Every new issue starts here. | the Project, when the issue is added |
| Draft | Needs a plan before it is built: Large, or a one-way door. The plan is being written or waits for Marco. | Triage, out of Backlog; `ship-it`, for a Ready item that turns out Large or one-way |
| Ready | Sorted, or its plan approved: it may be built. | Triage for Small two-way work; Marco's approval of the plan for Draft |
| In Progress | Being built. | `ship-it`, when it starts; nightshift right before it starts `ship-it`, so a second night does not take it |
| In Review | Built, its pull request open and being checked. A blocker sends it back to In Progress. | `ship-it`, when the pull request opens |
| Done | Merged. | `ship-it`, at the merge |

Paths through the row:

| Path | Status in order | Who moves it |
|---|---|---|
| Small work | Backlog, Ready, In Progress, In Review, Done | Triage, nightshift, `ship-it` |
| Large work or a one-way door | Backlog, Draft, Ready, In Progress, In Review, Done | Triage, Marco's approval, nightshift, `ship-it`; `plan-it` writes the plan while the item is in Draft and moves nothing |
| Direct Ship It | Backlog or Ready, then In Progress, In Review, Done | Marco starts `ship-it`; Triage runs inside it. Only Small two-way work takes this path: Large work or a one-way door goes to Draft first, whoever started it |
| A night | not its own path: nightshift takes everything in Ready | nightshift starts `ship-it` per item |

## Closed without a build

Not planned and Cannot Reproduce are not Status values. They are closed issues:

| Case | How it is closed |
|---|---|
| Not planned (an edge case, out of scope, a duplicate) | closed with reason "not planned"; a duplicate names its leading issue |
| Cannot Reproduce (a bug Triage could not reproduce) | closed with reason "not planned" and the label `cannot-reproduce` |

A closed issue stays findable. A repeat report of a Cannot Reproduce bug reopens it. A repeat of a duplicate is pointed to the leading issue and closed the same way.

## Type

The field is named **Item type** in the Project: GitHub reserves the name Type for its built-in issue types (Task, Bug, Feature), which a user account cannot rename to these three. Wherever this process says Type, it means Item type.

| Type | What it is |
|---|---|
| Roadmap | Direction, not yet a committed piece of work. Gets its own plan when it is due. |
| Plan | The tracking issue of a plan. |
| Issue | Everything else: a fix, a change, an idea. |

A plan is a Markdown file in `plans/` plus one tracking issue of Type Plan. The plan's frontmatter holds its header (`header.md`); the tracking issue links to the plan file and carries the Status. When the work started as an issue that went to Draft, that issue becomes the tracking issue (Type Plan): there is never a second item for the same plan.

## The Project

- [Workbench](https://github.com/users/byMarcoVogt/projects/1), user project number 1 of `byMarcoVogt`, private, linked to both repos. Read it with `gh project item-list 1 --owner byMarcoVogt`.
- Fields: Status (the six values above, in that order) and Item type (the three values above). Views: Board (by Status), and one table per Item type (Roadmaps, Plans, Issues).
- New issues of both repos are added on their own, with Status Backlog: the Project's built-in workflows "Auto-add to project" (one per repo) and "Item added to project" (sets Backlog). They are set only in the Project's web page; until they are on, whoever opens an issue adds it with Status Backlog. Item type of a new issue is set by Triage when it sorts it.
- Every open issue of both repos is in it with a Status. When the Project started (14.12.2026), each open issue came in with Item type Issue and its Status from its labels: `in-progress` gave In Progress, else `needs-you` gave Draft (it waits for Marco), else `ready` gave Ready, else Backlog.
- A closed issue is archived from the Project, whatever its Status: Done is kept for merged work, so the built-in workflow "Item closed" (it sets Done) stays off.

Ids and commands, for skills that read or move an item:

```text
Project       1, owner byMarcoVogt, id PVT_kwHOEZRBM84Bvy0Y
Status        field PVTSSF_lAHOEZRBM84Bvy0YzhtxpJU
              Backlog 72fc175b, Draft 0eefea26, Ready bca0ad33,
              In Progress 9851ff4f, In Review 7c024f85, Done 25346a77
Item type     field PVTSSF_lAHOEZRBM84Bvy0YzhtxpQI
              Roadmap 1e1b9917, Plan b075414e, Issue 20e9a163

read   gh project item-list 1 --owner byMarcoVogt --limit 500 --format json
       (each item has the keys "status" and "item type"; content.repository, content.number)
add    gh project item-add 1 --owner byMarcoVogt --url <issue url> --format json --jq .id
set    gh project item-edit --id <item id> --project-id PVT_kwHOEZRBM84Bvy0Y \
         --field-id <field id> --single-select-option-id <option id>
archive  gh project item-archive 1 --owner byMarcoVogt --id <item id>
```

`item-add` on an issue already in the Project returns its existing item id, so add then set also moves an item that is already there.

The labels `ready` and `in-progress` repeat Status from before the Project. They go once the skills read and write Status instead.
