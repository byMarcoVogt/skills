# Triage

Sorts a repo's open issues: each goes to Ready or Draft, stays in Backlog with what is missing, or is closed as a duplicate, not planned or cannot reproduce. A bug is reproduced before it is sorted, and the reproduction is kept as a failing test marked as expected, so CI stays green until the fix removes the mark. Dry run unless asked to write; two dry runs over the same issues print the same table.

It follows the header in [`process/header.md`](../../process/header.md) and the states in [`process/states.md`](../../process/states.md). `ship-it` calls it for one item, `nightshift` for a whole repo.
