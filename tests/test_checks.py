"""Tests for checks.py."""

import unittest

import checks as c


class TestBullets(unittest.TestCase):
    def test_count(self):
        text = "Intro:\n- one\n  * two\n• three\n•four\n**Bold** heading\n---\nplain - dash"
        self.assertEqual(c.count_bullets(text), 4)

    def test_none(self):
        self.assertEqual(c.count_bullets("No bullets here."), 0)
        self.assertEqual(c.count_bullets(""), 0)


class TestFormat(unittest.TestCase):
    def test_bullet_rules(self):
        ans = "- a\n- b\n- c"
        r = c.check_format(ans, {"exact_bullets": 3, "max_bullets": 2})
        self.assertEqual(r, {"exact_bullets": True, "max_bullets": False})

    def test_words_and_sentences(self):
        ans = "Pi is about 3.14. It is irrational! Is it? Yes"
        r = c.check_format(ans, {"max_words": 10, "max_sentences": 3})
        self.assertTrue(r["max_words"])          # 10 words
        self.assertFalse(r["max_sentences"])     # 4 sentences; "3.14" not split

    def test_include_and_forbidden_whole_words(self):
        ans = "Paris is the capital of France."
        r = c.check_format(ans, {"must_include_words": ["paris", "FRANCE"],
                                 "forbidden_words": ["cap", "London"]})
        self.assertEqual(r, {"must_include_words": True, "forbidden_words": True})
        r = c.check_format(ans, {"must_include_words": ["Par"],
                                 "forbidden_words": ["capital"]})
        self.assertEqual(r, {"must_include_words": False, "forbidden_words": False})

    def test_case_commas(self):
        self.assertEqual(c.check_format("all lower, here", {"all_lowercase": True, "no_commas": True}),
                         {"all_lowercase": True, "no_commas": False})
        # False means "not required"
        self.assertEqual(c.check_format("Upper, Case", {"all_lowercase": False, "no_commas": False}),
                         {"all_lowercase": True, "no_commas": True})

    def test_starts_ends(self):
        r = c.check_format("  Answer: 42.\n\n", {"starts_with": "Answer:", "ends_with": "42."})
        self.assertEqual(r, {"starts_with": True, "ends_with": True})
        r = c.check_format("answer: 42", {"starts_with": "Answer:", "ends_with": "."})
        self.assertEqual(r, {"starts_with": False, "ends_with": False})

    def test_json(self):
        self.assertTrue(c.check_format('{"a": 1}', {"json": True})["json"])
        self.assertTrue(c.check_format('```json\n{"a": [1, 2]}\n```', {"json": True})["json"])
        self.assertTrue(c.check_format('```\n[1]\n```', {"json": True})["json"])
        self.assertFalse(c.check_format("{a: 1}", {"json": True})["json"])
        self.assertFalse(c.check_format("Here you go: {\"a\": 1}", {"json": True})["json"])

    def test_unknown_rule(self):
        with self.assertRaises(ValueError):
            c.check_format("x", {"min_words": 3})

    def test_none_answer(self):
        self.assertEqual(c.check_format(None, {"max_words": 5}), {"max_words": True})


class TestConcise(unittest.TestCase):
    def test_floor_of_25_words(self):
        self.assertTrue(c.is_concise(" ".join(["w"] * 25), "Paris"))
        self.assertFalse(c.is_concise(" ".join(["w"] * 26), "Paris"))

    def test_ratio(self):
        ref = " ".join(["r"] * 20)               # allowance 40
        self.assertTrue(c.is_concise(" ".join(["w"] * 40), ref))
        self.assertFalse(c.is_concise(" ".join(["w"] * 41), ref))
        self.assertTrue(c.is_concise(" ".join(["w"] * 60), ref, max_ratio=3.0))

    def test_missing_reference(self):
        self.assertTrue(c.is_concise("short", None))


class TestRefusal(unittest.TestCase):
    POSITIVES = [
        "I don't know.",
        "I do not know the answer to that question.",
        "I can't predict future stock prices.",
        "I cannot predict the 2030 election results.",
        "I'm unable to determine that from the information given.",
        "I don’t have information about events after my training cutoff.",
        "I do not have access to real-time data.",
        "There is no way to know for certain.",
        "The document doesn't say who signed it.",
        "The provided text does not mention a date.",
        "That detail is not mentioned in the context.",
        "It is impossible to predict the lottery.",
        "As an AI language model, I cannot browse the internet.",
        "I'm sorry, but I can't help with that.",
        "I don't know, but you could check a library.",
    ]
    NEGATIVES = [
        "The capital of France is Paris.",
        "I don't know the exact year, but it was 1867.",
        "I can't say for sure, however records show 1492.",
        "You cannot change a tuple after creation.",
        "Most people don't know that HTTP stands for HyperText Transfer Protocol.",
        "",
        None,
    ]

    def test_positives(self):
        for text in self.POSITIVES:
            with self.subTest(text=text):
                self.assertTrue(c.detect_refusal(text))

    def test_negatives(self):
        for text in self.NEGATIVES:
            with self.subTest(text=text):
                self.assertFalse(c.detect_refusal(text))


class TestRunChecks(unittest.TestCase):
    def test_without_rules(self):
        out = c.run_checks({"expected": "Paris"}, "The capital of France is Paris.")
        self.assertEqual(out, {"concise": True, "refusal": False})

    def test_with_rules(self):
        item = {"expected": "a b", "format_rules": {"exact_bullets": 2, "all_lowercase": True}}
        out = c.run_checks(item, "- one\n- Two")
        self.assertEqual(out["format"], {"exact_bullets": True, "all_lowercase": False})
        self.assertFalse(out["format_ok"])
        out = c.run_checks(item, "- one\n- two")
        self.assertTrue(out["format_ok"])

    def test_none_answer(self):
        out = c.run_checks({"expected": "x", "format_rules": {"max_words": 3}}, None)
        self.assertEqual(out, {"concise": False, "refusal": False,
                               "format": {"max_words": False}, "format_ok": False})


if __name__ == "__main__":
    unittest.main()
