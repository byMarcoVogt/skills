import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import scan  # noqa: E402

FULL = """### Intent

Count words right when two spaces follow each other.

### Acceptance Criteria

- `count_words("a  b")` returns 2.

### Size

Small

### Dependencies

none
"""


def issue(body, comments=(), number=1):
    return {"number": number, "title": "t", "body": body, "state": "OPEN", "stateReason": "",
            "labels": [{"name": "bug"}], "author": {"login": "someone"},
            "comments": [{"body": c} for c in comments]}


class Header(unittest.TestCase):
    def test_full_header_has_nothing_missing(self):
        d = scan.describe(issue(FULL))
        self.assertEqual(d["missing"], [])
        self.assertEqual(d["header"]["size"], "Small")

    def test_no_response_counts_as_missing(self):
        body = FULL.replace("none", "_No response_").replace("Small", "_No response_")
        self.assertEqual(scan.describe(issue(body))["missing"], ["size", "dependencies"])

    def test_body_without_sections_misses_all_four(self):
        self.assertEqual(len(scan.describe(issue("It breaks."))["missing"]), 4)

    def test_size_outside_small_and_large_is_missing(self):
        self.assertIn("size", scan.describe(issue(FULL.replace("Small", "Medium")))["missing"])

    def test_crlf_and_trailing_space_do_not_change_the_hash(self):
        self.assertEqual(scan.body_sha(FULL), scan.body_sha(FULL.replace("\n", "  \r\n")))

    def test_agent_line_is_read(self):
        self.assertTrue(scan.describe(issue(FULL + "\nFiled by an agent.\n"))["filed_by_agent"])
        self.assertFalse(scan.describe(issue(FULL))["filed_by_agent"])

    def test_context_below_the_last_field_is_not_its_value(self):
        body = FULL.replace("none", "_No response_") + "\nLogs and context.\n"
        self.assertEqual(scan.describe(issue(body))["missing"], ["dependencies"])
        self.assertEqual(scan.describe(issue(FULL + "\nLogs.\n"))["header"]["dependencies"], "none")


    def test_empty_dependencies_with_notes_below_is_missing(self):
        body = FULL.replace("none\n", "\n\nSteps: run it twice.\n")
        self.assertIn("dependencies", scan.describe(issue(body))["missing"])

    def test_blank_dependencies_with_a_reference_in_notes_is_missing(self):
        body = FULL.replace("none\n", "\n\nChecked against #47 before filing.\n")
        self.assertIn("dependencies", scan.describe(issue(body))["missing"])

    def test_extra_blank_line_before_a_reference_is_read(self):
        body = FULL.replace("none\n", "\n\nowner/repo#12\n")
        self.assertEqual(scan.describe(issue(body))["missing"], [])

    def test_dependencies_as_references_are_read(self):
        body = FULL.replace("none\n", "- owner/repo#12\n- plans/2026-12-x.md\n")
        self.assertEqual(scan.describe(issue(body))["missing"], [])


class Verdict(unittest.TestCase):
    def marker(self, body, verdict="Ready"):
        return f"<!-- triage: verdict={verdict} sha={scan.body_sha(body)} reason=small-two-way -->\nTriage: {verdict}."

    def test_marker_without_reason_is_judged_again(self):
        c = f"<!-- triage: verdict=Ready sha={scan.body_sha(FULL)} -->"
        self.assertTrue(scan.describe(issue(FULL, [c]))["changed"])

    def test_no_verdict_means_changed_is_unknown(self):
        d = scan.describe(issue(FULL))
        self.assertIsNone(d["verdict"])
        self.assertIsNone(d["changed"])

    def test_unchanged_issue_keeps_its_verdict(self):
        d = scan.describe(issue(FULL, [self.marker(FULL)]))
        self.assertEqual(d["verdict"]["verdict"], "Ready")
        self.assertFalse(d["changed"])

    def test_edited_body_is_changed(self):
        self.assertTrue(scan.describe(issue(FULL + "\nMore.", [self.marker(FULL)]))["changed"])

    def test_comment_after_the_verdict_is_changed(self):
        self.assertTrue(scan.describe(issue(FULL, [self.marker(FULL), "It happens on Linux too."]))["changed"])

    def test_reason_is_read_from_the_marker(self):
        body = FULL
        c = f"<!-- triage: verdict=Backlog sha={scan.body_sha(body)} reason=missing: size, dependencies -->"
        self.assertEqual(scan.describe(issue(body, [c]))["verdict"]["reason"], "missing: size, dependencies")

    def test_test_pending_is_never_kept(self):
        c = f"<!-- triage: verdict=Backlog sha={scan.body_sha(FULL)} reason=test-pending: #9 -->"
        self.assertTrue(scan.describe(issue(FULL, [c]))["changed"])

    def test_newest_marker_wins(self):
        d = scan.describe(issue(FULL, ["old", self.marker(FULL, "Backlog"), self.marker(FULL, "Draft")]))
        self.assertEqual(d["verdict"]["verdict"], "Draft")
        self.assertFalse(d["changed"])


if __name__ == "__main__":
    unittest.main()
