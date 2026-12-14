---
name: triage
description: "Use when open issues should be sorted: each one to Ready or Draft, kept in Backlog with what is missing, or closed as a duplicate, not planned or cannot reproduce. A bug is reproduced first and its reproduction kept as a failing test. Dry run unless asked to write. Called by ship-it for its own item and by nightshift for a whole repo, or started as 'triage', 'sort the backlog', /triage."
metadata:
  version: "0.2.1"
---

# Triage

## Contract

**In:** one repo as `owner/name`, optionally issue numbers (default: every open issue in Backlog or not yet in the Project), and the mode: `dry run` (default) or `write`. Write only when the caller asks for it: the owner in words, `nightshift`, or `ship-it` for its own item.

**Out:** one table, one line per issue, sorted by number, and nothing else in a dry run:

```
Triage owner/name, dry run
#<N>  <verdict>  <reason>
```

- `<verdict>` is one of `Ready`, `Draft`, `Backlog`, `duplicate`, `not-planned`, `cannot-reproduce`, `completed`.
- `<reason>` is one of: `small-two-way`, `large`, `one-way`, `owner-choice`, `missing: <keys>` (keys of the header in its order, joined by `, `), `cannot-attempt: <kind>` (`tool`, `login`, `data` or `machine`), `reproduced: <test id>`, `not-reproduced`, `of #<L>`, `out-of-scope`, `edge-case`, `done-by <commit or pull request>`, `test-pending: #<pull request>` (write mode only), `past-backlog`.
- An issue whose earlier verdict still holds prints that verdict and reason with ` (kept)` after it. An issue named on the call that is past Backlog prints its Status and `past-backlog`, also when its verdict is kept: Triage never moves it back.
- Write mode adds below the table one line per change made, and does it: Status and Item type, the label, the comment, the close.

Two runs over the same unchanged issues print the same table (Idempotence). Callers name this skill and pass the In; they never restate its steps.

## The states

The states, their moves and the closed cases are in `process/states.md`, the header in `process/header.md`, both in this repo. Triage makes these moves: Backlog to Ready, Backlog to Draft, and closes without a build.

**Status and Item type.** Write mode moves the issue in the Project with the ids and commands in `process/states.md`: an issue not yet in it is added with Status Backlog; one that leaves Backlog gets its Status and its Item type, `Issue` for Ready, `Plan` for Draft (the issue becomes the plan's tracking issue); one Triage closes is archived. Until the skills read Status instead of labels, write mode also sets the label: Ready is `ready`, Draft is `needs-you`, Backlog neither. Triage moves only out of Backlog: an issue whose Status is Draft, Ready, In Progress or In Review is left alone, so a plan the owner approved is never sent back. The Project decides; a label only mirrors it. Without write access to the Project (the token scope `project`), write mode moves no state and writes no marker for Ready or Draft, and says so below the table.

## Read first

1. `python scan.py --repo <owner/name> --closed` (beside this file). Per issue it gives the header with missing fields, who filed it, the last verdict and whether the issue changed since. It is the only source for those facts.
2. Each issue's Status in the Project, read as `process/states.md` says.
3. The plans in `plans/` and their tracking issues, so an issue a plan already covers is found.
4. The repo's `AGENTS.md`, for its Overrides and what only the owner decides there.

**Incremental Triage.** An issue whose verdict is there, `changed` false, and whose Status still fits that verdict (Backlog for a verdict that left it in Backlog) keeps it, read from the marker: ` (kept)`, no new reading. Every other issue is judged in full. Closed issues with a verdict stay in the reading as the index, so a repeat is noticed. When there are more new issues than one context reads well, `role: bulk-read` agents read them in groups and return per issue what they checked and what they guess, apart. The verdicts stay yours.

## Sort

First group the issues that share a cause (step 2), so each lead is judged with all its reports. Then go in this order; the first that fits decides.

1. **Already done.** A merged change fixed it: `completed`, `done-by` that change. Check the change, do not trust the issue's word.
2. **Duplicate or repeat.** The same reported behaviour as another issue, open or closed: the other's case is already one of the lead's Acceptance Criteria or the same input with the same wrong result. A different symptom stays its own issue, even when one fix might close both; it may name the other under Dependencies. The leading issue is the oldest open one of the group. The others are `duplicate`, `of #<L>`, and close as not planned, and what they add goes into the lead's comment of this run. A lead is judged in full in this run unless it keeps its verdict (below) and the duplicate adds nothing new; only then does its comment repeat its marker. A lead past Backlog gets what the duplicate adds as a plain comment, without a marker. A repeat of an issue closed as a duplicate goes to that issue's lead. A repeat of any other issue closed with reason "not planned" (with or without `cannot-reproduce`) reopens the old one as lead, and it is judged again with the new report.
3. **Not planned.** Out of scope for the repo, or an edge case with no realistic case as `ship-it` judges findings. Only for issues an agent filed: an issue the owner filed or named stays a yes, and Triage only gives it its state (`ship-it` says how to tell who filed it).
4. **Header.** Any of the four fields missing: `Backlog`, `missing:` with their keys. Size is judged as `process/header.md` says, not taken as written: a Small that is plainly not clear and small is Large, and write mode gives the one-line reason in its comment, unless the owner wrote in the issue that it stays Small. A bug may lack Acceptance Criteria: its reproduction fills them, so it goes on to step 5. Write mode comments what is missing, with a proposed value for each, and leaves the fields to whoever filed it.
5. **Bug.** Behaviour the code or text already promises fails (a wish for new behaviour is not a bug): reproduce it before any other verdict (below).
6. **Draft.** Size Large, or a one-way door as `ship-it` names it (a change that is hard to take back; unsure is one-way), whoever filed it and whatever its size. A choice only the owner can make also needs a plan. The reason is the first that fits: `one-way`, `large`, `owner-choice`. Write mode names in its comment what the plan must settle.
7. **Ready.** Small, two-way, header complete, and for a bug its reproduction stored: `small-two-way`, or for a bug `reproduced:` with the test.

## Reproduce a bug

The reproduction is the fix's Definition of Done (Test Oracle, Oracle First): no bug goes to Ready without one.

1. In a scratch worktree at the commit, tag or branch the report names, else at the default branch's newest commit, follow the steps of the report as written. Run, do not only read.
2. **Cannot attempt** (Environment Constraint): a tool, login, data or machine is missing. That is not a failed reproduction: `Backlog`, `cannot-attempt:` with its kind, and in write mode the comment names what is missing and what would make it runnable.
3. **Not reproduced:** the steps run and the fault does not show. `cannot-reproduce`, `not-reproduced`. Write mode closes it with reason "not planned", adds the label `cannot-reproduce`, and comments the commands run and their output.
4. **Reproduced:** write the smallest test in the repo's own test framework, in the folder that holds the tests of the faulty code: a file `test_repro_<N>` with one test `test_repro_<N>`, in the framework's naming, so a second run names the same test. It fails on the bug. Mark it as an expected failure so the suite stays green until the fix: `@unittest.expectedFailure`, `@pytest.mark.xfail(strict=True)`, or the framework's mark that turns red once the test passes. A comment at the marker names the issue and says the fix removes the marker. Check both ways: the suite is green with the marker, and red without it (Mutation).
   Where the fault is in instructions, not code, a fresh agent that follows them is the run, and the reproduction is kept as a case file `cases/repro_<N>.md` in the skill's folder (input, what happened, what should): it stands where the test would, `<test id>` is its path, and its Acceptance Criteria line reads: a fresh agent that follows the fixed instructions gets what the case says should happen.

**Storing it (write mode).** The test is written into the issue's Acceptance Criteria, in place of the criterion it makes runnable, so the issue's Size does not change: "`<test id>` passes with its expected-failure marker removed (<the criterion it replaces>)." Then it lands:

- inside `ship-it`'s build of that same issue: as the first commit of that build, which removes the marker with the fix
- otherwise: as its own pull request that only adds the test, carried to the merge by `ship-it` like any change of its paths. The verdict, labels and Status are written only once the test is on the default branch. A test pull request still open at the end of the run leaves the issue in Backlog: its line and marker say `Backlog`, `test-pending: #<pull request>`, and a `test-pending` verdict is never kept, so the next run looks again. A test that could not be pushed as a pull request leaves the issue untouched (no criterion line, no marker): the next run judges it again.

`<test id>` is `<file path>::test_repro_<N>`, whatever the framework. A dry run reproduces too, in the scratch worktree, and names the test it would store; it keeps nothing.

## Writing

Only in write mode, and only these: Status and Item type in the Project, the labels above, the label `cannot-reproduce`, closing with reason "not planned" or "completed", reopening for a repeat, one comment per issue and run, the test of a reproduced bug and its Acceptance Criteria line. Nothing else in an issue is changed.

Every comment starts with the hidden marker that the next run reads, with the body hash `scan.py` printed after any edit of the body:

```
<!-- triage: verdict=<verdict> sha=<body_sha> reason=<reason> -->
```

Then the verdict and its reason in one or two plain sentences, with the evidence for a close. Text on GitHub follows `ship-it`'s rules. An unattended run never waits for the owner: what it cannot decide stays in Backlog with its reason, and the run goes on (Park and Continue).
