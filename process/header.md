# Shared header

The board's Gemeinsamer Header: the one header every work item carries: plan, issue and ticket. Only the header is shared; what follows it stays free per type. A small issue often fits in about two sentences.

This file is the header's one home. The issue templates and `plan-it`'s plan frontmatter follow it field by field and name it; they do not define a field of their own.

## Fields

Four fields, always all four, in this order.

| Field | Key | Value | Used by |
|---|---|---|---|
| Intent | `intent` | One sentence: what should be achieved, and why if it is not obvious. | Triage; whoever checks the pull request |
| Acceptance Criteria | `acceptance_criteria` | How you know it is done. Each criterion is binary: a check and the result expected, or for a bug the reproduction that fails before and passes after. Fixed before the build; changing one takes an amendment with a reason. | static and dynamic verification of the pull request; its summary |
| Size | `size` | `Small` or `Large`, a judgment, not a count. Small is work that is clear and small: with a two-way door it goes straight to `ship-it`. Large is work that is unclear or big: it gets a plan and more checking. The door is judged apart (below). Whoever sets or corrects Size gives a one-line reason, in the item's text or Triage's comment. Fitting in about two sentences is a rough hint for Small, never a rule. Marco can always overrule. | effort scaling in `ship-it` |
| Dependencies | `dependencies` | What must be done first: issues as `owner/repo#N`, plans as their path in `plans/`. `none` when nothing. | nightshift, for order and batching |

The field name is what a person reads (the issue form's label). The key is what a file or a script reads (the frontmatter key, the issue form's `id`).

## In a plan: frontmatter

A plan file in `plans/` starts with the header as YAML frontmatter, keys in the order above:

```yaml
---
intent: "One sentence: what should be achieved."
acceptance_criteria:
  - "A check and the result expected."
size: Small
dependencies: none
---
```

`acceptance_criteria` is a list, one criterion per entry. In a plan these are its done-when; the plan's done-when section may repeat them in more words, never with other content. `dependencies` is `none` or a list.

## In an issue: four sections

An issue's body starts with the four fields as `### ` headings, in the order above, each followed by its value:

```markdown
### Intent

One sentence.

### Acceptance Criteria

- A check and the result expected.

### Size

Small

### Dependencies

none
```

This is what the issue form in `.github/ISSUE_TEMPLATE/work-item.yml` renders, so an issue filed from the form and one filed with `gh issue create --body-file` read the same. The form has exactly these four fields. Logs and other context go below the four sections in a body file, or into a comment after the form.

GitHub enforces a form's required fields only in public repositories. In a private repository a field can arrive empty, rendered as `_No response_`: that counts as missing, never as `none`, and Triage moves the item to Ready or Draft only once all four are filled. Closing it as a duplicate or not planned needs no header.

## Not in the header

- **The door** (one-way or two-way) is not a header field. Changes under `.github/` and to the guards and gate are one-way by their paths, decided by the gate; how an item names its door otherwise belongs to effort scaling in `ship-it`.
- **State and type** are not in the header: they are the Project's Status and Item type fields, see `states.md`.
