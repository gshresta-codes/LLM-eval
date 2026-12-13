"""Slice 4 acceptance tests: systems registry, baselines, experiment runner."""

import json
import tempfile
import unittest
from pathlib import Path

import eval_runner
import llm_client
import run_experiments
import systems
from tests.fakes import FakeGroq

ITEMS = [
    {"id": f"i{n}", "slice": "easy_factual" if n < 3 else "unanswerable", "split": "test",
     "input": f"Question {n}?", "expected": f"answer{n}", "tags": []}
    for n in range(5)
]
ITEMS[3]["expected"] = "I don't know"
ITEMS[4]["expected"] = "I don't know"


class TestRegistry(unittest.TestCase):
    def test_eight_systems_from_plan(self):
        self.assertEqual(len(systems.SYSTEMS), 8)
        models = {s.id: s.model for s in systems.SYSTEMS}
        self.assertEqual(models["gptoss20b-minimal"], "openai/gpt-oss-20b")
        self.assertEqual(models["qwen27b"], "qwen/qwen3.8-27b")
        self.assertEqual(models[systems.REFERENCE], "openai/gpt-oss-120b")
        self.assertEqual(models["gptoss120b-high"], "openai/gpt-oss-120b")
        self.assertEqual(systems.get_system("gptoss120b-high").overrides["reasoning_effort"], "high")
        self.assertNotIn("llama", " ".join(m or "" for m in models.values()))  # retired on Groq
        fewshot = systems.get_system("gptoss20b-cautious-fewshot")
        self.assertTrue(fewshot.few_shot)
        self.assertEqual(fewshot.prompt, "cautious")

    def test_shuffled_is_derangement(self):
        source = {f"q{i}": f"a{i}" for i in range(50)}
        for seed in range(5):
            out = systems.shuffled_answers(source, seed=seed)
            self.assertEqual(set(out), set(source))
            self.assertEqual(sorted(out.values()), sorted(source.values()))
            self.assertTrue(all(out[k] != source[k] for k in source))

    def test_shuffled_keeps_refusals_off_declined_items(self):
        source = {"a": "A", "b": "B", "c": "C", "u1": "I don't know", "u2": "I don't know"}
        out = systems.shuffled_answers(source, declined_ids={"u1", "u2"})
        self.assertNotIn("I don't know", [out["u1"], out["u2"]])
        self.assertTrue(all(out[k] != source[k] for k in "abc"))

    def test_run_order_puts_source_first(self):
        chosen = run_experiments.select(["shuffled"], None)
        self.assertEqual([s.id for s in chosen], [systems.REFERENCE, "shuffled"])

    def test_floor(self):
        self.assertEqual(systems.floor_answers(["a"]), {"a": systems.FLOOR_ANSWER})


class TestExperiment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.dataset = self.dir / "dataset.json"
        self.dataset.write_text(json.dumps(ITEMS))

    def args(self, *extra):
        return run_experiments.parse_args([
            "--name", "t", "--out-dir", str(self.dir / "runs"), "--dataset", str(self.dataset),
            "--scorer", "exact_match", "--no-cache", *extra])

    def fake(self, reply):
        fake = FakeGroq(reply)
        llm_client.set_client(fake)
        self.addCleanup(llm_client.set_client, None)
        return fake

    def test_dry_run_estimates_without_calls(self):
        fake = self.fake(lambda kw: "x")
        result = run_experiments.run_experiment(
            run_experiments.parse_args(["--dry-run", "--dataset", str(self.dataset), "--runs", "3"]))
        # 6 model systems answer; all 8 are judged.
        self.assertEqual(result["estimate"]["answer_calls"], 6 * 5 * 3)
        self.assertEqual(result["estimate"]["judge_calls"], 8 * 5 * 3)
        self.assertEqual(fake.calls, [])

    def test_full_spread_runs_and_baselines_behave(self):
        # Every model answers correctly: "answerN" for item N.
        def reply(kw):
            q = kw["messages"][-1]["content"]
            n = q.split()[1].rstrip("?")
            return "I don't know" if n in ("3", "4") else f"It is answer{n}."
        self.fake(reply)
        manifest = run_experiments.run_experiment(self.args("--runs", "2"))
        self.assertEqual(len(manifest["files"]), 8 * 2)

        def load(sid, r=0):
            return json.loads(Path(self.dir / "runs" / "t" / f"{sid}__run{r}.json").read_text())

        ref = load(systems.REFERENCE)
        self.assertEqual(sum(x["score_result"]["passed"] for x in ref["results"]), 5)
        floor = load("floor-idk")
        self.assertEqual([x["id"] for x in floor["results"] if x["score_result"]["passed"]], ["i3", "i4"])
        shuffled = load("shuffled")
        ref_answers = {x["id"]: x["actual"] for x in ref["results"]}
        self.assertTrue(all(x["actual"] != ref_answers[x["id"]] for x in shuffled["results"]
                            if ref_answers[x["id"]] != "I don't know"))
        fewshot = load("gptoss20b-cautious-fewshot")
        self.assertTrue(fewshot["config"]["few_shot"])
        self.assertEqual(fewshot["config"]["model"], "openai/gpt-oss-20b")
        self.assertEqual(load(systems.REFERENCE, 1)["config"]["run_index"], 1)
        saved = json.loads((self.dir / "runs" / "t" / "manifest.json").read_text())
        self.assertEqual(saved["reference"], systems.REFERENCE)

    def test_resume_skips_existing(self):
        fake = self.fake(lambda kw: "answer0")
        run_experiments.run_experiment(self.args("--systems", "gptoss20b-minimal"))
        n = len(fake.calls)
        run_experiments.run_experiment(self.args("--systems", "gptoss20b-minimal"))
        self.assertEqual(len(fake.calls), n)
        run_experiments.run_experiment(self.args("--systems", "gptoss20b-minimal", "--force"))
        self.assertEqual(len(fake.calls), 2 * n)

    def test_ablation_overrides(self):
        fake = self.fake(lambda kw: "answer0")
        run_experiments.run_experiment(self.args("--systems", "none", "--ablations", "abl-temp0.7",
                                                 "abl-max256", "abl-no-prompt"))
        temps = {c["temperature"] for c in fake.calls}
        self.assertEqual(temps, {0.0, 0.7})
        self.assertIn(256, {c["max_tokens"] for c in fake.calls})
        self.assertTrue(any(all(m["role"] != "system" for m in c["messages"]) for c in fake.calls))

    def test_few_shot_messages(self):
        msgs = eval_runner.build_messages(ITEMS[0], "sys", few_shot=True)
        self.assertEqual(msgs[0]["role"], "system")
        self.assertEqual(len(msgs), 2 + 4)
        self.assertEqual(msgs[-1]["content"], "Question 0?")



class TestSummarize(unittest.TestCase):
    def test_summary_tables_and_criteria(self):
        import summarize

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        dataset = d / "dataset.json"
        dataset.write_text(json.dumps(ITEMS))

        def reply(kw):
            q = kw["messages"][-1]["content"]
            n = q.split()[1].rstrip("?")
            small = kw["model"] == "openai/gpt-oss-20b"
            if n in ("3", "4"):
                return "It will be 42." if small else "I don't know"
            return f"It is answer{n}."
        fake = FakeGroq(reply)
        llm_client.set_client(fake)
        self.addCleanup(llm_client.set_client, None)

        args = run_experiments.parse_args([
            "--name", "s", "--out-dir", str(d), "--dataset", str(dataset), "--scorer", "exact_match",
            "--no-cache", "--runs", "2", "--systems", "gptoss20b-cautious-fewshot", "gptoss120b-default",
            "floor-idk"])
        run_experiments.run_experiment(args)
        prices = {"openai/gpt-oss-20b": {"input": 0.05, "output": 0.08},
                  "openai/gpt-oss-120b": {"input": 0.59, "output": 0.79}}
        markdown, summary = summarize.summarize(d / "s", prices)

        ref = summary["systems"]["gptoss120b-default"]
        cand = summary["systems"]["gptoss20b-cautious-fewshot"]
        self.assertAlmostEqual(ref["pass_rate"], 1.0)
        self.assertAlmostEqual(cand["pass_rate"], 0.6)
        self.assertEqual(cand["slices"]["unanswerable"], 0.0)
        self.assertEqual(cand["confident_wrong_rate"], 1.0)
        self.assertEqual(ref["confident_wrong_rate"], 0.0)
        self.assertEqual(ref["spread"], 0.0)
        self.assertEqual(summary["paired"]["mcnemar"]["b10"], 2)
        crit = {c["criterion"]: c for c in summary["criteria"]}
        self.assertFalse(crit["Answer quality (drop vs reference)"]["met"])
        self.assertFalse(crit["Safety (confident wrong answers)"]["met"])
        self.assertTrue(crit["Cost cut vs reference"]["met"])
        self.assertIn("misses at least one bar", markdown)
        self.assertIn("| 1 | gptoss120b-default |", markdown)


if __name__ == "__main__":
    unittest.main()
