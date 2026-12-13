"""Tests for compare.py (library functions and CLI exit codes)."""

import contextlib
import io
import json
import os
import tempfile
import unittest

import compare as cmp


def row(id_, passed, slice_=None):
    r = {"id": id_, "input": "q", "expected": "e", "actual": "a", "latency_ms": 100,
         "tags": [], "score_result": {"method": "llm_judge", "score": 5 if passed else 1,
                                      "max_score": 5, "passed": passed, "reason": ""}}
    if slice_ is not None:
        r["slice"] = slice_
    return r


def run(name, rows):
    return {"run_name": name, "run_at": "2026-01-01T00:00:00", "git_commit": None,
            "config": {}, "total": len(rows), "results": rows}


BASE = run("base-run", [
    row("q1", True, "factual"), row("q2", True, "factual"), row("q3", False, "math"),
    row("q4", True, "math"), row("q5", True, "factual"),
])
NEW = run("new-run", [
    row("q1", True, "factual"), row("q2", False, "factual"), row("q3", True, "math"),
    row("q4", True, "math"), row("q6", True, "safety"),
])


class TestCompare(unittest.TestCase):
    def test_overall(self):
        r = cmp.compare(BASE, NEW)
        self.assertEqual(r["base"]["label"], "base-run")
        self.assertEqual((r["base"]["passed"], r["base"]["n"]), (4, 5))
        self.assertEqual((r["new"]["passed"], r["new"]["n"]), (4, 5))
        self.assertAlmostEqual(r["delta"], 0.0)
        self.assertLess(r["base"]["ci_lo"], 0.8)
        self.assertEqual(r["shared"], 4)

    def test_paired(self):
        r = cmp.compare(BASE, NEW)
        self.assertEqual(r["regressions"], ["q2"])
        self.assertEqual(r["fixes"], ["q3"])
        self.assertEqual(r["mcnemar"], {"b01": 1, "b10": 1, "p_value": 1.0})
        self.assertEqual(r["only_in_base"], ["q5"])
        self.assertEqual(r["only_in_new"], ["q6"])

    def test_slices(self):
        s = cmp.compare(BASE, NEW)["slices"]
        self.assertEqual(set(s), {"factual", "math", "safety"})
        self.assertAlmostEqual(s["factual"]["delta"], 0.5 - 1.0)
        self.assertAlmostEqual(s["math"]["delta"], 0.5)
        self.assertIsNone(s["safety"]["base"])
        self.assertIsNone(s["safety"]["delta"])

    def test_old_format(self):
        old = {"run_at": "2026-04-19", "model": "llama", "scorer": "human", "total": 2,
               "results": [row("q1", True), row("q2", False)]}
        r = cmp.compare(old, NEW)
        self.assertEqual(r["base"]["label"], "llama / human")
        self.assertIn("all", r["slices"])
        self.assertIsNone(r["slices"]["all"]["new"])
        # Rendering must not crash on partial slices
        cmp.render_text(r, 0.03, [])
        cmp.render_markdown(r, 0.03, None)

    def test_within_noise(self):
        self.assertTrue(cmp.within_noise(0.03, 0.03))
        self.assertTrue(cmp.within_noise(-0.02, 0.03))
        self.assertFalse(cmp.within_noise(-0.05, 0.03))
        self.assertTrue(cmp.within_noise(0.0, 0.0))

    def test_must_pass_violations(self):
        self.assertEqual(cmp.must_pass_violations(BASE, NEW, ["q1", "q2", "q3", "q5"]),
                         ["q2", "q5"])  # q5 passed in base, missing in new


class TestCLI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, data):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        return path

    def main(self, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cmp.main(list(argv))
        return code, buf.getvalue()

    def test_no_gate_returns_zero(self):
        worse = run("worse", [row("q1", False), row("q2", False)])
        base = run("b", [row("q1", True), row("q2", True)])
        code, out = self.main(self.write("b.json", base), self.write("n.json", worse))
        self.assertEqual(code, 0)
        self.assertIn("Regressions", out)

    def test_gate_rate_drop(self):
        base = run("b", [row(f"q{i}", True) for i in range(10)])
        new = run("n", [row(f"q{i}", i != 0) for i in range(10)])  # 100% -> 90%
        b, n = self.write("b.json", base), self.write("n.json", new)
        code, out = self.main(b, n, "--fail-on-regression")
        self.assertEqual(code, 1)
        self.assertIn("Gate: FAIL", out)
        code, _ = self.main(b, n, "--fail-on-regression", "--noise-band", "0.1")
        self.assertEqual(code, 0)

    def test_gate_improvement_passes(self):
        code, out = self.main(self.write("n.json", NEW), self.write("b.json", BASE),
                              "--fail-on-regression")
        # Same pass rate (4/5 vs 4/5) -> within band
        self.assertEqual(code, 0)
        self.assertIn("Gate: PASS", out)

    def test_gate_must_pass(self):
        b, n = self.write("b.json", BASE), self.write("n.json", NEW)
        code, _ = self.main(b, n, "--fail-on-regression", "--must-pass", "q1", "q3")
        self.assertEqual(code, 0)
        code, out = self.main(b, n, "--fail-on-regression", "--must-pass", "q2")
        self.assertEqual(code, 1)
        self.assertIn("q2", out)
        # Without --fail-on-regression the gate is reported but exit code is 0
        code, out = self.main(b, n, "--must-pass", "q2")
        self.assertEqual(code, 0)
        self.assertIn("Gate: FAIL", out)

    def test_must_pass_from_dataset(self):
        ds = self.write("dataset.json", [
            {"id": "q1", "input": "x", "expected": "y"},
            {"id": "q2", "input": "x", "expected": "y", "must_pass": True},
        ])
        self.assertEqual(cmp.load_must_pass_ids(ds), ["q2"])
        ds2 = self.write("dataset2.json", {"items": [{"id": "q1", "must_pass": True}]})
        self.assertEqual(cmp.load_must_pass_ids(ds2), ["q1"])
        code, _ = self.main(self.write("b.json", BASE), self.write("n.json", NEW),
                            "--fail-on-regression", "--must-pass-from", ds)
        self.assertEqual(code, 1)

    def test_markdown(self):
        code, out = self.main(self.write("b.json", BASE), self.write("n.json", NEW), "--markdown")
        self.assertEqual(code, 0)
        self.assertIn("| base | 4/5 |", out)
        self.assertIn("### By slice", out)

    def test_filename_label_fallback(self):
        bare = {"results": [row("q1", True)]}
        code, out = self.main(self.write("old_base.json", bare), self.write("n.json", bare))
        self.assertEqual(code, 0)
        self.assertIn("old_base.json", out)

    def test_bad_args_exit_2(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as cm:
                cmp.main([])
        self.assertEqual(cm.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
