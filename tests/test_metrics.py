"""Tests for metrics.py. Expected values are hand-computed (see comments)."""

import math
import statistics
import unittest

import metrics as m


class TestPassRateAndWilson(unittest.TestCase):
    def test_pass_rate(self):
        self.assertEqual(m.pass_rate([True, False, True, True]), 0.75)
        self.assertEqual(m.pass_rate([]), 0.0)

    def test_wilson_all_pass(self):
        # lo = n / (n + z^2) = 20 / 23.8416 = 0.83887 when k == n
        lo, hi = m.wilson_ci(20, 20)
        self.assertAlmostEqual(lo, 0.8389, places=4)
        self.assertEqual(hi, 1.0)

    def test_wilson_half(self):
        # Standard published value for 5/10: (0.2366, 0.7634)
        lo, hi = m.wilson_ci(5, 10)
        self.assertAlmostEqual(lo, 0.2366, places=4)
        self.assertAlmostEqual(hi, 0.7634, places=4)

    def test_wilson_zero_and_empty(self):
        lo, hi = m.wilson_ci(0, 20)
        self.assertEqual(lo, 0.0)
        self.assertAlmostEqual(hi, 1 - 0.8389, places=4)  # symmetric to 20/20
        self.assertEqual(m.wilson_ci(0, 0), (0.0, 1.0))

    def test_wilson_bad_k(self):
        with self.assertRaises(ValueError):
            m.wilson_ci(5, 3)


class TestBootstrap(unittest.TestCase):
    def test_deterministic(self):
        vals = [True, False, True, True, False, True, True, True]
        self.assertEqual(m.bootstrap_ci(vals, n_boot=500, seed=1),
                         m.bootstrap_ci(vals, n_boot=500, seed=1))

    def test_constant(self):
        self.assertEqual(m.bootstrap_ci([True] * 10, n_boot=200), (1.0, 1.0))
        self.assertEqual(m.bootstrap_ci([3.0, 3.0], n_boot=200), (3.0, 3.0))

    def test_contains_mean_and_bounded(self):
        vals = [1] * 14 + [0] * 6
        lo, hi = m.bootstrap_ci(vals, n_boot=2000)
        self.assertLess(lo, 0.7)
        self.assertGreater(hi, 0.7)
        self.assertGreaterEqual(lo, 0.0)
        self.assertLessEqual(hi, 1.0)

    def test_empty_raises(self):
        with self.assertRaises(ValueError):
            m.bootstrap_ci([])

    def test_paired_identical(self):
        a = [True, False, True]
        self.assertEqual(m.paired_bootstrap_diff(a, a, n_boot=200), (0.0, 0.0, 0.0))

    def test_paired_diff_sign(self):
        a = [False] * 10
        b = [True] * 6 + [False] * 4
        diff, lo, hi = m.paired_bootstrap_diff(a, b, n_boot=2000)
        self.assertAlmostEqual(diff, 0.6)
        self.assertLessEqual(lo, diff)
        self.assertGreaterEqual(hi, diff)
        self.assertGreater(lo, 0.0)

    def test_paired_length_mismatch(self):
        with self.assertRaises(ValueError):
            m.paired_bootstrap_diff([True], [True, False])


class TestMcNemar(unittest.TestCase):
    @staticmethod
    def _pairs(n00, n01, n10, n11):
        a = [False] * n00 + [False] * n01 + [True] * n10 + [True] * n11
        b = [False] * n00 + [True] * n01 + [False] * n10 + [True] * n11
        return a, b

    def test_no_discordant(self):
        a, b = self._pairs(3, 0, 0, 7)
        self.assertEqual(m.mcnemar(a, b), {"b01": 0, "b10": 0, "p_value": 1.0})

    def test_exact_small(self):
        # b01=1, b10=5: n=6, P(X<=1) = (1+6)/64, p = 14/64
        a, b = self._pairs(2, 1, 5, 4)
        r = m.mcnemar(a, b)
        self.assertEqual((r["b01"], r["b10"]), (1, 5))
        self.assertAlmostEqual(r["p_value"], 14 / 64)

    def test_exact_one_sided_all(self):
        # b01=0, b10=5: p = 2 * (1/32) = 0.0625
        a, b = self._pairs(0, 0, 5, 0)
        self.assertAlmostEqual(m.mcnemar(a, b)["p_value"], 0.0625)

    def test_balanced_clamped_to_one(self):
        a, b = self._pairs(0, 3, 3, 0)
        self.assertEqual(m.mcnemar(a, b)["p_value"], 1.0)


class TestAgreement(unittest.TestCase):
    def test_kappa_textbook(self):
        # Wikipedia example: yes/yes 20, yes/no 5, no/yes 10, no/no 15
        # po = 0.7, pe = 0.5*0.6 + 0.5*0.4 = 0.5, kappa = 0.4
        x = ["Y"] * 20 + ["Y"] * 5 + ["N"] * 10 + ["N"] * 15
        y = ["Y"] * 20 + ["N"] * 5 + ["Y"] * 10 + ["N"] * 15
        self.assertAlmostEqual(m.raw_agreement(x, y), 0.7)
        self.assertAlmostEqual(m.cohen_kappa(x, y), 0.4)

    def test_kappa_perfect_and_undefined(self):
        self.assertAlmostEqual(m.cohen_kappa([1, 2, 1, 3], [1, 2, 1, 3]), 1.0)
        self.assertIsNone(m.cohen_kappa([True] * 5, [True] * 5))
        self.assertIsNone(m.cohen_kappa([], []))

    def test_kappa_one_constant_rater(self):
        # pe = 0.5, po = 0.5 -> 0
        self.assertAlmostEqual(m.cohen_kappa(["a", "a"], ["a", "b"]), 0.0)

    def test_confusion_fail_is_positive(self):
        truth = [False, False, True, True, False]
        pred = [False, True, False, True, False]
        cm = m.confusion_matrix(truth, pred)
        self.assertEqual(cm, {"tp": 2, "fp": 1, "fn": 1, "tn": 1})
        p, r = m.precision_recall_fail(truth, pred)
        self.assertAlmostEqual(p, 2 / 3)
        self.assertAlmostEqual(r, 2 / 3)

    def test_precision_recall_undefined(self):
        # No predicted fails and no true fails
        self.assertEqual(m.precision_recall_fail([True, True], [True, True]), (None, None))
        # True fails exist but none predicted: precision undefined, recall 0
        self.assertEqual(m.precision_recall_fail([False], [True]), (None, 0.0))


class TestLatency(unittest.TestCase):
    def test_percentile_matches_statistics_inclusive(self):
        data = [535, 120, 980, 410, 300, 2200, 760, 615, 50]
        qs = statistics.quantiles(data, n=100, method="inclusive")
        for q in (5, 25, 50, 75, 95, 99):
            self.assertAlmostEqual(m.percentile(data, q), qs[q - 1], places=9)
        self.assertEqual(m.percentile(data, 0), 50)
        self.assertEqual(m.percentile(data, 100), 2200)
        self.assertEqual(m.percentile([7], 95), 7)

    def test_percentile_errors(self):
        with self.assertRaises(ValueError):
            m.percentile([], 50)
        with self.assertRaises(ValueError):
            m.percentile([1, 2], 101)

    def test_latency_summary(self):
        s = m.latency_summary([100, None, 200, 300, 400])
        self.assertEqual(s["n"], 4)
        self.assertEqual(s["p50"], 250)
        self.assertAlmostEqual(s["p95"], 385)
        self.assertEqual(s["mean"], 250)
        self.assertEqual(m.latency_summary([None]),
                         {"p50": None, "p95": None, "mean": None, "n": 0})


class TestSliceBreakdown(unittest.TestCase):
    def test_breakdown(self):
        rows = [
            {"id": "a", "slice": "factual", "score_result": {"passed": True}},
            {"id": "b", "slice": "factual", "score_result": {"passed": False}},
            {"id": "c", "score_result": {"passed": True}},           # old row, no slice
            {"id": "d", "slice": "math", "score_result": {"passed": None}},
        ]
        out = m.slice_breakdown(rows)
        self.assertEqual(set(out), {"factual", "all", "math"})
        self.assertEqual(out["factual"]["n"], 2)
        self.assertEqual(out["factual"]["passed"], 1)
        self.assertEqual(out["factual"]["pass_rate"], 0.5)
        lo, hi = m.wilson_ci(1, 2)
        self.assertEqual((out["factual"]["ci_lo"], out["factual"]["ci_hi"]), (lo, hi))
        self.assertEqual(out["all"]["passed"], 1)
        self.assertEqual(out["math"]["passed"], 0)
        self.assertTrue(math.isclose(out["math"]["pass_rate"], 0.0))


if __name__ == "__main__":
    unittest.main()
