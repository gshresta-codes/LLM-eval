"""scripts/sync_wiki.py reads the verdict from every verification comment format in use."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import sync_wiki  # noqa: E402


class VerdictTests(unittest.TestCase):
    def test_bold_label_then_verdict(self):
        self.assertEqual(sync_wiki.parse_verdict("## Verification\n\n**Verdict:** PASS. 6/6 criteria met."),
                         "PASS")

    def test_verdict_with_comment(self):
        self.assertEqual(sync_wiki.parse_verdict("**Verdict:** FAIL, now fixed. Criteria 1, 2 and 4 met."),
                         "FAIL, now fixed")

    def test_verdict_inside_bold(self):
        # The format that crashed the sync on PRs #13 and #16.
        self.assertEqual(sync_wiki.parse_verdict("**Verdict: PASS** (independent verify-worker)"), "PASS")

    def test_missing_or_unexpected(self):
        self.assertEqual(sync_wiki.parse_verdict(None), "Not verified yet")
        self.assertEqual(sync_wiki.parse_verdict("## Verification\n\nAll good."), "See report")

    def test_follow_up_without_verdict_keeps_earlier_verdict(self):
        checks = ["## Verification\n\n**Verdict: PASS** (verify-worker)", "## Verification update\n\nCI is green."]
        self.assertEqual(sync_wiki.latest_verdict(checks), "PASS")
        self.assertEqual(sync_wiki.latest_verdict([]), "Not verified yet")


if __name__ == "__main__":
    unittest.main()
