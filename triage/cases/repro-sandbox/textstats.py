"""A tiny module with one known bug, kept as the seeded input of Triage's reproduction check.

The bug is on purpose and stays: `count_words` splits on single spaces, so two spaces in a row count an
empty word. `cases/README.md` says how the case runs.
"""


def count_words(text: str) -> int:
    """The number of words in text."""
    return len(text.split(" ")) if text else 0
