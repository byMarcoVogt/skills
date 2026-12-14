# Triage cases

Stored for later, not run: evals are paused. All data here is synthetic.

## `repro-sandbox/`

A tiny module with one bug kept on purpose (`count_words` counts an extra word for a double space), its passing tests, and `test_repro_47.py`: the reproduction Triage stored for the seeded issue byMarcoVogt/skills#47, marked as an expected failure. `python -m unittest discover -s skills/triage/cases/repro-sandbox` prints `OK (expected failures=1)`; without the marker it fails.

## Contract case

How the callers call Triage, and what must come back. The input is the four seeded issues below, filed in the repo with these bodies, each body ending in `Filed by an agent.`.

| Seed | Title | Body in short |
|---|---|---|
| A | count_words counts an extra word when two spaces follow each other | Full header, Small, none. Acceptance Criteria: `count_words("a  b")` returns 2. Names the branch that holds the sandbox |
| B | count_words returns 0 for a single word | Full header, Small, none. Acceptance Criteria: `count_words("word")` returns 1. The claim is false: it returns 1 |
| C | count_words counts words in every script and language | Full header, Large, none. Three criteria, one a library choice |
| D | textstats miscounts text with double spaces | No header, one sentence: same cause as A |

**Call 1, as `nightshift` calls it:** Triage, repo `<owner/name>`, mode `dry run`, issues A to D. Expected, with A to D as their numbers, run twice, the same both times:

```
Triage <owner/name>, dry run
#A  Ready  reproduced: skills/triage/cases/repro-sandbox/test_repro_A.py::test_repro_A
#B  cannot-reproduce  not-reproduced
#C  Draft  large
#D  duplicate  of #A
```

**Call 2, write mode, same issues:** A gets `ready`, its test stored with the expected-failure marker and named in its Acceptance Criteria; B is closed as not planned with label `cannot-reproduce`; C gets `needs-you`; in the Project A is Ready with Item type Issue, C is Draft with Item type Plan; D is closed as not planned and named in A's comment. Each gets one comment that starts with the `triage:` marker. A dry run of A and C right after prints `#A  Ready  past-backlog` and `#C  Draft  past-backlog`: Triage never moves them back.

**Call 3, as `ship-it` calls it for its own item:** Triage, repo `<owner/name>`, issue A, mode `write`. Expected: the same line for A as above, and the test goes into `ship-it`'s build of A as its first commit.

First run 14.12.2026 on byMarcoVogt/skills#47 to #50: two fresh agents' dry runs printed the same table, matching the one above; the write run ended as Call 2 says.
