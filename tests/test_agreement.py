"""Slice 5 acceptance tests: agreement-study tooling."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import agreement
import llm_client
from tests.fakes import FakeGroq


def make_answers(n_sys=4, n_items=30, fail_every=4):
    out = []
    for s in range(n_sys):
        for i in range(n_items):
            out.append({"system": f"sys{s}", "model": "qwen/x" if s % 2 else "openai/gpt-oss-20b",
                        "id": f"q{i}", "slice": f"slice{i % 3}", "actual": f"a{s}-{i}",
                        "judge_passed": (i + s) % fail_every != 0, "judge_score": None})
    return out


class TestSetups(unittest.TestCase):
    def test_setup_matrix(self):
        self.assertEqual(len(agreement.SETUPS), 16)
        for name in agreement.CORE_SETUPS:
            self.assertIn(name, agreement.SETUPS)
        same = agreement.SETUPS["gptoss-scale5-norubric-reason"]
        self.assertEqual(same["judge_model"], "openai/gpt-oss-120b")
        cross = agreement.SETUPS["qwen-binary-rubric-reason"]
        self.assertEqual(cross["judge_model"], "qwen/qwen3.8-27b")

    def test_family(self):
        self.assertEqual(agreement.family("qwen/qwen3.8-27b"), "qwen")
        self.assertEqual(agreement.family("openai/gpt-oss-120b"), "gptoss")
        self.assertIsNone(agreement.family(None))


class TestSample(unittest.TestCase):
    def test_stratified_third_failures_and_spread(self):
        answers = make_answers()
        chosen = agreement.stratified_sample(answers, 60, seed=1)
        self.assertEqual(len(chosen), 60)
        fails = sum(not a["judge_passed"] for a in chosen)
        self.assertEqual(fails, 20)
        self.assertEqual(len({a["system"] for a in chosen}), 4)
        self.assertEqual(len({a["sample_id"] for a in chosen}), 60)
        again = agreement.stratified_sample(make_answers(), 60, seed=1)
        self.assertEqual([a["actual"] for a in chosen], [a["actual"] for a in again])

    def test_tops_up_when_few_passes(self):
        answers = [{**a, "judge_passed": False} for a in make_answers(1, 10)]
        self.assertEqual(len(agreement.stratified_sample(answers, 8)), 8)


class TestStudyFlow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        items = [{"id": f"q{i}", "slice": "s", "input": f"Q{i}?", "expected": f"ref{i}",
                  "must_include": [f"ref{i}"], "must_not_say": [f"wrong{i}"]} for i in range(6)]
        (self.d / "dataset.json").write_text(json.dumps(items))
        sample = {"experiment": "x", "dataset": str(self.d / "dataset.json"),
                  "items": [{"sample_id": f"s{i:03d}", "id": f"q{i}", "actual": f"ans{i}"} for i in range(6)]}
        (self.d / "sample.json").write_text(json.dumps(sample))
        meta = {f"s{i:03d}": {"system": "a", "model": "qwen/qwen3.8-27b" if i < 3 else "openai/gpt-oss-20b",
                              "id": f"q{i}", "slice": "s", "judge_passed": True, "judge_score": 5}
                for i in range(6)}
        (self.d / "sample_meta.json").write_text(json.dumps(meta))

    def fake(self, reply):
        llm_client.set_client(FakeGroq(reply))
        self.addCleanup(llm_client.set_client, None)

    def test_label_is_blind_and_resumable(self):
        args = agreement.build_parser().parse_args(["--dir", str(self.d), "label", "--annotator", "me"])
        answers = iter(["p", "", "f", "bad", "q"])
        buf = io.StringIO()
        with redirect_stdout(buf):
            agreement.cmd_label(args, input_fn=lambda _: next(answers))
        shown = buf.getvalue()
        self.assertNotIn("judge", shown.lower().replace("judged", ""))
        self.assertIn("REFERENCE", shown)
        labels = json.loads((self.d / "labels_me.json").read_text())
        self.assertEqual(sorted(v["label"] for v in labels.values()), ["fail", "pass"])
        answers = iter(["p", ""] * 10)
        with redirect_stdout(io.StringIO()):
            agreement.cmd_label(args, input_fn=lambda _: next(answers))
        self.assertEqual(len(json.loads((self.d / "labels_me.json").read_text())), 6)

    def test_judge_analyze(self):
        # Human: q0..q2 pass, q3..q5 fail. A judge that passes everything vs one that
        # reads the answer number.
        (self.d / "labels_me.json").write_text(json.dumps(
            {f"s{i:03d}": {"label": "pass" if i < 3 else "fail", "note": ""} for i in range(6)}))
        (self.d / "labels_friend.json").write_text(json.dumps(
            {f"s{i:03d}": {"label": "pass" if i < 2 else "fail", "note": ""} for i in range(6)}))

        def reply(kw):
            prompt = kw["messages"][0]["content"]
            n = int(prompt.split("chatbot:\nans")[1][0])
            good = n < 3
            if "VERDICT" in prompt:
                return f"REASON: r\nVERDICT: {'CORRECT' if good else 'INCORRECT'}"
            return "REASON: r\nSCORE: 5"
        self.fake(reply)
        verdicts = agreement.judge_sample(json.loads((self.d / "sample.json").read_text()),
                                          agreement._load_items(str(self.d / "dataset.json")),
                                          ["gptoss-binary-rubric-reason", "gptoss-scale5-rubric-reason"])
        (self.d / "judge_verdicts.json").write_text(json.dumps(verdicts))
        result = agreement.analyze(self.d, "me")
        binary = result["setups"]["gptoss-binary-rubric-reason"]
        self.assertEqual(binary["kappa"], 1.0)
        self.assertEqual(binary["fail_recall"], 1.0)
        lenient = result["setups"]["gptoss-scale5-rubric-reason"]
        self.assertEqual(lenient["fail_recall"], 0.0)
        self.assertEqual(lenient["kappa"], 0.0)
        self.assertEqual(result["best_setup"], "gptoss-binary-rubric-reason")
        friend = result["human_human"]["friend"]
        self.assertAlmostEqual(friend["raw_agreement"], 5 / 6)
        self.assertAlmostEqual(friend["kappa"], 2 / 3)
        self.assertIn("original-run-judge", result["setups"])
        self.assertIn("Best setup", agreement.render_analysis(result))

    def test_bias_checks(self):
        items = agreement._load_items(str(self.d / "dataset.json"))
        sample = json.loads((self.d / "sample.json").read_text())
        meta = json.loads((self.d / "sample_meta.json").read_text())

        # A judge that likes long answers and a Llama judge that is 1 point kinder to everything.
        def reply(kw):
            prompt = kw["messages"][0]["content"]
            if "VERDICT" in prompt:
                padded = "general context" in prompt
                return f"VERDICT: {'CORRECT' if padded else 'INCORRECT'}"
            return "SCORE: 4" if kw["model"].startswith("openai/gpt-oss") else "SCORE: 3"
        self.fake(reply)
        sp = agreement.self_preference(sample, meta, items)
        self.assertEqual(sp["mean_gap_gptoss_minus_qwen_judge"], {"qwen": 1.0, "gptoss": 1.0})
        self.assertEqual(sp["self_preference_estimate"], 0.0)
        setup = agreement.SETUPS["gptoss-binary-rubric-reason"]
        lb = agreement.length_bias(sample, items, setup)
        self.assertEqual(lb["fail_to_pass_when_padded"], 6)
        rc = agreement.reference_copy(items, setup)
        self.assertEqual((rc["n"], rc["wrongly_passed"]), (6, 0))

    def test_reference_copy_catches_lenient_judge(self):
        items = agreement._load_items(str(self.d / "dataset.json"))
        self.fake(lambda kw: "REASON: matches the reference\nVERDICT: CORRECT")
        setup = agreement.SETUPS["gptoss-binary-rubric-reason"]
        rc = agreement.reference_copy(items, setup)
        self.assertEqual(rc["wrongly_passed"], 6)
        prompt = llm_client.get_client().calls[0]["messages"][0]["content"]
        self.assertIn("Also, wrong0.", prompt)


if __name__ == "__main__":
    unittest.main()
