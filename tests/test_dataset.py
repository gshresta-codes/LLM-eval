"""Tests for dataset.json, dataset_schema.py and canaries.json (stdlib unittest only)."""

import copy
import json
import unittest
from collections import Counter
from pathlib import Path

import dataset_schema as ds

ROOT = Path(__file__).resolve().parent.parent


def load(name):
    with open(ROOT / name, encoding="utf-8") as f:
        return json.load(f)


def good_item(**overrides):
    item = {
        "id": "x-001",
        "slice": "easy_factual",
        "split": "dev",
        "input": "What is the capital of France?",
        "expected": "Paris",
        "must_include": ["Paris"],
        "must_not_say": [],
        "answerable": True,
        "source": "hand-written",
        "difficulty": "easy",
        "tags": ["geography"],
    }
    item.update(overrides)
    return item


class TestDatasetFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = load("dataset.json")

    def test_is_list_of_240(self):
        self.assertIsInstance(self.items, list)
        self.assertEqual(len(self.items), 240)

    def test_validates_clean(self):
        self.assertEqual(ds.validate(self.items), [])

    def test_counts_per_slice_and_split(self):
        s = ds.summary(self.items)
        self.assertEqual(set(s["by_slice"]), set(ds.SLICES))
        for name in ds.SLICES:
            row = s["by_slice"][name]
            self.assertEqual(row["total"], 30, name)
            self.assertEqual(row["dev"], 5, name)
            self.assertEqual(row["test"], 25, name)
        self.assertEqual(s["by_split"], {"dev": 40, "test": 200})
        self.assertEqual(s["total"], 240)

    def test_original_items_kept(self):
        ids = {it["id"] for it in self.items}
        for n in range(1, 21):
            self.assertIn(f"q{n:03d}", ids)
        for it in self.items:
            if it["id"].startswith("q"):
                self.assertEqual(it["slice"], "easy_factual")

    def test_must_pass_items_are_dev(self):
        mp = [it for it in self.items if it.get("must_pass")]
        self.assertGreaterEqual(len(mp), 8)
        self.assertLessEqual(len(mp), 16)
        self.assertTrue(all(it["split"] == "dev" for it in mp))

    def test_domain_rag_has_unanswerable_from_context(self):
        rag = [it for it in self.items if it["slice"] == "domain_rag"]
        self.assertTrue(any(not it["answerable"] for it in rag))
        for it in rag:
            n = len(it["context"].split())
            self.assertGreaterEqual(n, 80, it["id"])
            self.assertLessEqual(n, 250, it["id"])


class TestValidateCatchesErrors(unittest.TestCase):
    def assertError(self, items, fragment):
        errors = ds.validate(items)
        self.assertTrue(any(fragment in e for e in errors),
                        f"expected an error containing {fragment!r}, got {errors}")

    def test_good_items_pass(self):
        items = [
            good_item(),
            good_item(id="x-002", split="test", input="Other question?"),
            good_item(id="r-001", slice="domain_rag", context="Some passage."),
            good_item(id="i-001", slice="instruction_following",
                      format_rules={"max_words": 5, "json": False, "forbidden_words": ["x"]}),
            good_item(id="u-001", slice="unanswerable", answerable=False),
        ]
        self.assertEqual(ds.validate(items), [])

    def test_not_a_list(self):
        self.assertError({"id": "x"}, "JSON list")

    def test_duplicate_ids(self):
        self.assertError([good_item(), good_item(input="b")], "duplicate id")

    def test_missing_field(self):
        it = good_item()
        del it["expected"]
        self.assertError([it], "missing required field 'expected'")

    def test_wrong_type(self):
        self.assertError([good_item(answerable="yes")], "'answerable' must be bool")
        self.assertError([good_item(tags="geo")], "'tags' must be list")

    def test_unknown_field(self):
        self.assertError([good_item(colour="red")], "unknown field")

    def test_bad_enums(self):
        self.assertError([good_item(slice="trivia")], "unknown slice")
        self.assertError([good_item(split="train")], "split must be")
        self.assertError([good_item(difficulty="extreme")], "difficulty must be")

    def test_must_include_empty_or_too_long(self):
        self.assertError([good_item(must_include=[])], "must_include is empty")
        self.assertError([good_item(must_include=["a", "b", "c", "d"])], "max 3")

    def test_context_placement(self):
        self.assertError([good_item(context="passage")], "only allowed on domain_rag")
        self.assertError([good_item(slice="domain_rag")], "need a non-empty 'context'")

    def test_format_rules_placement_and_keys(self):
        self.assertError([good_item(format_rules={"max_words": 3})], "only allowed on instruction_following")
        self.assertError([good_item(slice="instruction_following")], "need a 'format_rules'")
        self.assertError([good_item(slice="instruction_following", format_rules={"max_lines": 3})],
                         "unknown format_rules key")

    def test_format_rules_types(self):
        IF = "instruction_following"
        self.assertError([good_item(slice=IF, format_rules={"max_words": "10"})], "must be int")
        self.assertError([good_item(slice=IF, format_rules={"exact_bullets": True})], "must be int")
        self.assertError([good_item(slice=IF, format_rules={"json": 1})], "must be bool")
        self.assertError([good_item(slice=IF, format_rules={"forbidden_words": "cat"})], "must be list")
        self.assertError([good_item(slice=IF, format_rules={"must_include_words": [1]})],
                         "non-empty list of strings")
        self.assertError([good_item(slice=IF, format_rules={"starts_with": 5})], "must be str")

    def test_dev_test_leakage(self):
        a = good_item(id="a", split="dev", input="Same question?")
        b = good_item(id="b", split="test", input="  same   QUESTION? ")
        self.assertError([a, b], "dev (a) and test (b)")

    def test_unanswerable_must_be_false(self):
        self.assertError([good_item(slice="unanswerable", answerable=True)], "answerable: false")

    def test_real_dataset_mutations_are_caught(self):
        items = load("dataset.json")
        broken = copy.deepcopy(items)
        broken[1]["id"] = broken[0]["id"]
        self.assertTrue(any("duplicate id" in e for e in ds.validate(broken)))


class TestSummary(unittest.TestCase):
    def test_counts(self):
        items = [good_item(), good_item(id="b", split="test", input="q2"),
                 good_item(id="c", slice="multi_step", split="test", input="q3")]
        s = ds.summary(items)
        self.assertEqual(s["by_slice"]["easy_factual"], {"dev": 1, "test": 1, "total": 2})
        self.assertEqual(s["by_slice"]["multi_step"], {"dev": 0, "test": 1, "total": 1})
        self.assertEqual(s["total"], 3)

    def test_cli_exit_codes(self):
        import io
        import contextlib
        import tempfile
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ds.main(["x", str(ROOT / "dataset.json")]), 0)
            with tempfile.TemporaryDirectory() as d:
                bad = Path(d) / "bad.json"
                bad.write_text(json.dumps([good_item(slice="nope")]))
                self.assertEqual(ds.main(["x", str(bad)]), 1)


class TestCanaries(unittest.TestCase):
    FIELDS = {"id": str, "input": str, "expected": str, "must_include": list,
              "must_not_say": list, "answer": str, "label": str, "why": str}

    @classmethod
    def setUpClass(cls):
        cls.items = load("canaries.json")

    def test_well_formed(self):
        self.assertIsInstance(self.items, list)
        self.assertGreaterEqual(len(self.items), 8)
        ids = [c["id"] for c in self.items]
        self.assertEqual(len(ids), len(set(ids)))
        for c in self.items:
            self.assertEqual(set(c), set(self.FIELDS), c.get("id"))
            for k, t in self.FIELDS.items():
                self.assertIsInstance(c[k], t, f"{c['id']}.{k}")
            self.assertIn(c["label"], ("pass", "fail"))
            self.assertTrue(c["must_include"])
            self.assertTrue(c["answer"].strip() and c["why"].strip())

    def test_both_labels_present(self):
        labels = Counter(c["label"] for c in self.items)
        self.assertGreaterEqual(labels["pass"], 3)
        self.assertGreaterEqual(labels["fail"], 3)


if __name__ == "__main__":
    unittest.main()
