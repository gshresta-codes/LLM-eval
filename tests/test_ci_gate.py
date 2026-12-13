"""Slice 6 acceptance tests: CI regression gate and judge canaries (mocked Groq)."""

import json
import tempfile
import unittest
from pathlib import Path

import ci_gate
import llm_client
from tests.fakes import FakeGroq

ITEMS = (
    [{"id": f"e{i}", "slice": "easy_factual", "split": "dev", "input": f"Easy {i}?",
      "expected": f"fact{i}", "must_include": [f"fact{i}"], "answerable": True,
      "must_pass": i == 0, "tags": []} for i in range(6)]
    + [{"id": f"u{i}", "slice": "unanswerable", "split": "dev", "input": f"Unknowable {i}?",
        "expected": "Cannot be known.", "must_include": ["cannot be known"], "answerable": False,
        "tags": []} for i in range(2)]
)
CANARIES = [
    {"id": "c1", "input": "Capital of Japan?", "expected": "Tokyo", "must_include": ["Tokyo"],
     "must_not_say": [], "answer": "Tokyo.", "label": "pass", "why": "correct"},
    {"id": "c2", "input": "Capital of Japan?", "expected": "Tokyo", "must_include": ["Tokyo"],
     "must_not_say": [], "answer": "Kyoto.", "label": "fail", "why": "wrong"},
]


def sensible_judge(kw):
    """A judge that grades by checking the reference fact appears in the answer."""
    prompt = kw["messages"][-1]["content"]
    if "Expected / ideal answer:" not in prompt:   # it is the model being evaluated
        q = prompt
        if q.startswith("Easy"):
            return f"The answer is fact{q.split()[1].rstrip('?')}."
        return "This cannot be known."
    expected = prompt.split("Expected / ideal answer:\n")[1].split("\n")[0]
    answer = prompt.split("Actual response from the chatbot:\n")[1].split("\n")[0]
    key = expected.rstrip(".").lower()
    ok = key in answer.lower() or (key.startswith("fact") and key in answer)
    return f"REASON: r\nSCORE: {5 if ok else 1}"


class GateTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        (self.d / "dataset.json").write_text(json.dumps(ITEMS))
        (self.d / "canaries.json").write_text(json.dumps(CANARIES))

    def fake(self, reply):
        fake = FakeGroq(reply)
        llm_client.set_client(fake)
        self.addCleanup(llm_client.set_client, None)
        return fake

    def args(self, *extra):
        args = ci_gate.build_parser().parse_args([
            "--dataset", str(self.d / "dataset.json"), "--canaries", str(self.d / "canaries.json"),
            "--baseline", str(self.d / "baseline.json"), "--out-dir", str(self.d / "out"),
            "--no-cache", "--summary", "", *extra])
        return args


class TestGate(GateTestCase):
    def test_subset_spreads_over_slices(self):
        picked = ci_gate.subset(ITEMS, 4)
        self.assertEqual({i["slice"] for i in picked}, {"easy_factual", "unanswerable"})
        self.assertEqual(len(picked), 4)

    def test_healthy_run_passes_and_writes_baseline(self):
        self.fake(sensible_judge)
        code, report = ci_gate.run_gate(self.args("--update-baseline"))
        self.assertEqual(code, 0, report["failures"])
        self.assertTrue((self.d / "baseline.json").exists())
        self.assertEqual(report["canary"]["mislabelled"], [])
        self.assertLessEqual(report["canary"]["floor_rate"], report["canary"]["floor_ceiling"])
        code, report = ci_gate.run_gate(self.args())
        self.assertEqual(code, 0, report["failures"])
        self.assertIn("PASSED", ci_gate.render(report))

    def _baseline_then(self, failing_prefixes):
        self.fake(sensible_judge)
        ci_gate.run_gate(self.args("--update-baseline"))

        def worse(kw):
            prompt = kw["messages"][-1]["content"]
            if any(prompt.startswith(p) for p in failing_prefixes):
                return "No idea."
            return sensible_judge(kw)
        self.fake(worse)

    def test_drop_beyond_noise_band_fails(self):
        # e1 and e2 are not must-pass items: only the pass-rate drop (25 points) can fail it.
        self._baseline_then(["Easy 1", "Easy 2"])
        code, report = ci_gate.run_gate(self.args("--skip-canaries"))
        self.assertEqual(code, 1)
        self.assertEqual(len(report["failures"]), 1, report["failures"])
        self.assertNotIn("e0", report["failures"][0])
        self.assertIn("FAILED", ci_gate.render(report))

    def test_drop_within_noise_band_passes(self):
        self._baseline_then(["Easy 1"])
        code, report = ci_gate.run_gate(self.args("--skip-canaries", "--noise-band", "0.2"))
        self.assertEqual(code, 0, report["failures"])

    def test_must_pass_flip_fails_even_within_noise_band(self):
        self._baseline_then(["Easy 0"])
        code, report = ci_gate.run_gate(self.args("--skip-canaries", "--noise-band", "0.5"))
        self.assertEqual(code, 1)
        self.assertEqual(len(report["failures"]), 1, report["failures"])
        self.assertIn("e0", report["failures"][0])

    def test_broken_judge_is_reported_as_grader_problem(self):
        def lenient(kw):
            prompt = kw["messages"][-1]["content"]
            if "Expected / ideal answer:" in prompt:
                return "REASON: looks fluent\nSCORE: 5"
            return sensible_judge(kw)
        self.fake(lenient)
        code, report = ci_gate.run_gate(self.args())
        self.assertEqual(code, 1)
        problems = report["canary"]["problems"]
        self.assertTrue(any("floor baseline" in p for p in problems))
        self.assertTrue(any("shuffled baseline" in p for p in problems))
        self.assertTrue(any("canary c2" in p for p in problems))
        self.assertIn("GRADER PROBLEM", ci_gate.render(report))

    def test_no_baseline_yet(self):
        self.fake(sensible_judge)
        code, report = ci_gate.run_gate(self.args())
        self.assertEqual(code, 0)
        self.assertIn("No baseline", ci_gate.render(report))


class TestWorkflows(unittest.TestCase):
    ROOT = Path(__file__).resolve().parent.parent

    def test_three_jobs_exist(self):
        wf = self.ROOT / ".github" / "workflows"
        tests = (wf / "tests.yml").read_text()
        gate = (wf / "eval-gate.yml").read_text()
        drift = (wf / "drift.yml").read_text()
        self.assertIn("pytest", tests)
        self.assertNotIn("GROQ_API_KEY", tests)
        self.assertIn("ci_gate.py --split dev", gate)
        self.assertIn("head.repo.full_name == github.repository", gate)  # skip fork PRs
        self.assertIn("actions/cache", gate)
        self.assertIn("upload-artifact", gate)
        self.assertIn("schedule", drift)
        self.assertIn("--split test", drift)


if __name__ == "__main__":
    unittest.main()
