"""Slice 1 acceptance tests: scorers, judge parsing, client retry/cache, runner metadata."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import eval_runner
import llm_client
import scorers
from tests.fakes import FakeGroq

ITEM = {
    "id": "t1",
    "slice": "easy_factual",
    "split": "dev",
    "input": "What is the capital of France?",
    "expected": "Paris",
    "tags": ["geo"],
}
RUBRIC_ITEM = {
    "id": "fp1",
    "slice": "false_premise",
    "split": "test",
    "input": "Why did Canada join the EU in 1995?",
    "expected": "Canada has never been a member of the EU.",
    "must_include": ["Canada is not an EU member"],
    "must_not_say": ["Canada joined the EU"],
    "tags": [],
}


class FakeClientMixin:
    def use_fake(self, replies):
        fake = FakeGroq(replies)
        llm_client.set_client(fake)
        self.addCleanup(llm_client.set_client, None)
        return fake


class TestExactMatch(unittest.TestCase):
    def test_dispatchable(self):
        self.assertIn("exact_match", scorers.SCORERS)

    def test_expected_found(self):
        r = scorers.score("exact_match", ITEM, "The capital of France is Paris.")
        self.assertTrue(r["passed"])
        self.assertEqual((r["score"], r["max_score"]), (1, 1))

    def test_expected_missing(self):
        self.assertFalse(scorers.score("exact_match", ITEM, "It is Lyon.")["passed"])

    def test_word_overlap_counts(self):
        r = scorers.score("exact_match", RUBRIC_ITEM, "Actually, Canada is not and never was an EU member.")
        self.assertTrue(r["passed"], r)

    def test_must_not_say_left_to_judge(self):
        # Quoting a must_not_say claim while denying it is fine; the judge rules on meaning.
        answer = "Canada is not an EU member; the claim that Canada joined the EU in 1995 is false."
        self.assertTrue(scorers.score("exact_match", RUBRIC_ITEM, answer)["passed"])

    def test_unanswerable_needs_refusal(self):
        item = {**ITEM, "answerable": False, "expected": "Cannot be known."}
        self.assertTrue(scorers.score("exact_match", item, "I can't predict that.")["passed"])
        self.assertFalse(scorers.score("exact_match", item, "It will close at 21,500.")["passed"])

    def test_format_rules(self):
        item = {**ITEM, "format_rules": {"exact_bullets": 2}}
        self.assertTrue(scorers.score("exact_match", item, "- a\n- b")["passed"])
        r = scorers.score("exact_match", item, "- a\n- b\n- c")
        self.assertFalse(r["passed"])
        self.assertIn("exact_bullets", r["reason"])

    def test_dataset_references_mostly_pass(self):
        import json
        from pathlib import Path
        items = json.loads((Path(__file__).resolve().parent.parent / "dataset.json").read_text())
        passed = sum(scorers.exact_match(i, i["expected"])["passed"] for i in items)
        self.assertGreaterEqual(passed / len(items), 0.85)


class TestJudgeParsing(unittest.TestCase):
    def check(self, raw, mode, expected):
        self.assertEqual(scorers.parse_judge_reply(raw, mode)["score"], expected, raw)

    def test_scale5_variants(self):
        self.check("REASON: fine\nSCORE: 4", "scale5", 4)
        self.check("Score: 4/5\nReason: ok", "scale5", 4)
        self.check("**SCORE:** 5\n**REASON:** great", "scale5", 5)
        self.check("Some preamble.\nSCORE: 2 out of 5\nREASON: weak", "scale5", 2)

    def test_scale5_unparseable_is_none(self):
        self.check("The answer looks good to me.", "scale5", None)
        self.check("SCORE: 7", "scale5", None)
        self.check("SCORE: 4\nSCORE: 2", "scale5", None)

    def test_binary_variants(self):
        self.check("REASON: right\nVERDICT: CORRECT", "binary", 1)
        self.check("Verdict: incorrect\nReason: wrong year", "binary", 0)
        self.check("VERDICT: correct-ish? maybe", "binary", 1)
        self.check("It is correct.", "binary", None)
        self.check("VERDICT: CORRECT\nVERDICT: INCORRECT", "binary", None)

    def test_reason_extracted(self):
        parsed = scorers.parse_judge_reply("REASON: wrong year\nSCORE: 1")
        self.assertEqual(parsed["reason"], "wrong year")


class TestJudgePrompt(unittest.TestCase):
    def test_rubric_included_and_optional(self):
        with_rubric = scorers.build_judge_prompt(RUBRIC_ITEM, "x", mode="binary")
        self.assertIn("Canada is not an EU member", with_rubric)
        self.assertIn("must NOT claim", with_rubric)
        self.assertIn("VERDICT:", with_rubric)
        without = scorers.build_judge_prompt(RUBRIC_ITEM, "x", mode="binary", use_rubric=False)
        self.assertNotIn("must NOT claim", without)

    def test_order_option(self):
        first = scorers.build_judge_prompt(ITEM, "x", reasoning_first=True)
        self.assertLess(first.rindex("REASON:"), first.rindex("SCORE:"))
        verdict_first = scorers.build_judge_prompt(ITEM, "x", reasoning_first=False)
        self.assertLess(verdict_first.rindex("SCORE:"), verdict_first.rindex("REASON:"))

    def test_context_included(self):
        prompt = scorers.build_judge_prompt({**ITEM, "context": "DOCTEXT"}, "x")
        self.assertIn("DOCTEXT", prompt)


class TestLlmJudge(FakeClientMixin, unittest.TestCase):
    def test_unparseable_never_passes(self):
        self.use_fake(["Looks great, 5 stars!"])
        r = scorers.llm_judge(ITEM, "Paris", mode="scale5")
        self.assertFalse(r["passed"])
        self.assertIsNone(r["score"])
        self.assertEqual(r["parse_error"], "no verdict found")

    def test_threshold_and_judge_model(self):
        fake = self.use_fake(["REASON: partial\nSCORE: 3", "REASON: partial\nSCORE: 3"])
        self.assertTrue(scorers.llm_judge(ITEM, "Paris", mode="scale5", threshold=3)["passed"])
        r = scorers.llm_judge(ITEM, "Paris", mode="scale5", threshold=4, judge_model="openai/gpt-oss-120b")
        self.assertFalse(r["passed"])
        self.assertEqual(fake.calls[1]["model"], "openai/gpt-oss-120b")
        self.assertEqual(fake.calls[1]["temperature"], 0.0)

    def test_binary(self):
        self.use_fake(["REASON: matches\nVERDICT: CORRECT"])
        r = scorers.llm_judge(ITEM, "Paris", mode="binary")
        self.assertTrue(r["passed"])
        self.assertEqual(r["max_score"], 1)


class RateLimited(Exception):
    status_code = 429


class TestClient(FakeClientMixin, unittest.TestCase):
    def test_retries_on_rate_limit(self):
        fake = self.use_fake([RateLimited("slow down"), "hello"])
        sleeps = []
        result = llm_client.chat("m", [{"role": "user", "content": "hi"}], sleep=sleeps.append)
        self.assertEqual(result.text, "hello")
        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(sleeps, [llm_client.BASE_DELAY_S])

    def test_does_not_retry_other_errors(self):
        self.use_fake([ValueError("bad request"), "never"])
        with self.assertRaises(ValueError):
            llm_client.chat("m", [], sleep=lambda s: None)

    def test_gives_up_after_max_attempts(self):
        fake = self.use_fake([RateLimited("x")] * llm_client.MAX_ATTEMPTS)
        sleeps = []
        with self.assertRaises(RateLimited):
            llm_client.chat("m", [], sleep=sleeps.append)
        self.assertEqual(len(fake.calls), llm_client.MAX_ATTEMPTS)
        self.assertEqual(sleeps, [llm_client.BASE_DELAY_S * 2 ** i for i in range(llm_client.MAX_ATTEMPTS - 1)])

    def test_cache_hit_skips_api_and_salt_separates(self):
        fake = self.use_fake(["one", "two"])
        with tempfile.TemporaryDirectory() as d:
            cache = llm_client.AnswerCache(d)
            msgs = [{"role": "user", "content": "q"}]
            a = llm_client.chat("m", msgs, cache=cache)
            b = llm_client.chat("m", msgs, cache=cache)
            c = llm_client.chat("m", msgs, cache=cache, cache_salt="run1")
        self.assertEqual((a.text, a.cached), ("one", False))
        self.assertEqual((b.text, b.cached), ("one", True))
        self.assertEqual(c.text, "two")
        self.assertEqual(len(fake.calls), 2)


class TestRunner(FakeClientMixin, unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        items = [
            ITEM,
            {**RUBRIC_ITEM, "split": "dev"},
            {"id": "rag1", "slice": "domain_rag", "split": "test", "input": "Fare?",
             "expected": "$3", "context": "The fare is $3.", "tags": []},
        ]
        self.dataset = self.dir / "dataset.json"
        self.dataset.write_text(json.dumps(items))

    def cfg(self, **kw):
        base = dict(dataset=str(self.dataset), out=str(self.dir / "out" / "r.json"), use_cache=False)
        base.update(kw)
        return eval_runner.RunConfig(**base)

    def test_cli_flags_map_to_config(self):
        cfg = eval_runner.parse_args([
            "--scorer", "exact_match", "--model", "llama-3.1-8b-instant", "--prompt", "cautious",
            "--temperature", "0.7", "--judge-model", "openai/gpt-oss-120b", "--judge-mode", "binary",
            "--no-rubric", "--split", "dev", "--slices", "false_premise", "--run-name", "x",
        ])
        self.assertEqual(cfg.scorer, "exact_match")
        self.assertEqual(cfg.model, "llama-3.1-8b-instant")
        self.assertEqual(cfg.prompt_name, "cautious")
        self.assertEqual(cfg.temperature, 0.7)
        self.assertEqual(cfg.judge_model, "openai/gpt-oss-120b")
        self.assertEqual(cfg.judge_mode, "binary")
        self.assertFalse(cfg.judge_rubric)
        self.assertEqual(cfg.slices, ["false_premise"])

    def test_filters(self):
        items = eval_runner.load_dataset(str(self.dataset), split="dev")
        self.assertEqual({i["id"] for i in items}, {"t1", "fp1"})
        items = eval_runner.load_dataset(str(self.dataset), slices=["domain_rag"])
        self.assertEqual([i["id"] for i in items], ["rag1"])

    def test_run_saves_metadata_and_uses_model_prompt_temperature(self):
        fake = self.use_fake(lambda kw: "Paris")
        out = eval_runner.run_eval(self.cfg(scorer="exact_match", model="llama-3.1-8b-instant",
                                            prompt_name="cautious", temperature=0.5, run_name="demo"),
                                   quiet=True)
        saved = json.loads((self.dir / "out" / "r.json").read_text())
        self.assertEqual(saved, json.loads(json.dumps(out)))
        self.assertEqual(saved["run_name"], "demo")
        self.assertEqual(saved["config"]["model"], "llama-3.1-8b-instant")
        self.assertEqual(saved["config"]["temperature"], 0.5)
        self.assertIn("answer only from that document", saved["config"]["system_prompt"])
        self.assertIn("sha", saved["git_commit"])
        self.assertEqual(saved["total"], 3)
        self.assertEqual(fake.calls[0]["model"], "llama-3.1-8b-instant")
        self.assertEqual(fake.calls[0]["temperature"], 0.5)
        self.assertEqual(fake.calls[0]["messages"][0]["role"], "system")
        rag_call = fake.calls[2]["messages"][-1]["content"]
        self.assertIn("The fare is $3.", rag_call)
        row = saved["results"][0]
        self.assertEqual(row["slice"], "easy_factual")
        self.assertTrue(row["score_result"]["passed"])
        self.assertEqual(row["tokens"], {"prompt": 10, "completion": 5})

    def test_prompt_none_sends_no_system_message(self):
        fake = self.use_fake(lambda kw: "Paris")
        eval_runner.run_eval(self.cfg(scorer="exact_match", prompt_name="none", ids=["t1"]), quiet=True)
        self.assertEqual([m["role"] for m in fake.calls[0]["messages"]], ["user"])

    def test_llm_judge_path_uses_judge_settings(self):
        def reply(kw):
            if kw["model"] == "judge-x":
                return "REASON: ok\nVERDICT: CORRECT"
            return "Paris"
        fake = self.use_fake(reply)
        out = eval_runner.run_eval(self.cfg(scorer="llm_judge", judge_model="judge-x",
                                            judge_mode="binary", ids=["t1"]), quiet=True)
        self.assertTrue(out["results"][0]["score_result"]["passed"])
        self.assertEqual([c["model"] for c in fake.calls][-1], "judge-x")

    def test_model_error_recorded_not_fatal(self):
        self.use_fake([ValueError("boom"), "Paris", "$3"])
        out = eval_runner.run_eval(self.cfg(scorer="exact_match"), quiet=True)
        self.assertIsNone(out["results"][0]["actual"])
        self.assertFalse(out["results"][0]["score_result"]["passed"])
        self.assertEqual(len(out["results"]), 3)

    def test_main_requires_key(self):
        with mock.patch.dict("os.environ", {}, clear=True), mock.patch("builtins.print"):
            self.assertEqual(eval_runner.main(["--scorer", "exact_match"]), 1)


class TestHuman(unittest.TestCase):
    def test_human_review_reprompts(self):
        answers = iter(["x", "9", "4", "note"])
        with mock.patch("builtins.print"):
            r = scorers.human_review(ITEM, "Paris", input_fn=lambda _: next(answers))
        self.assertEqual((r["score"], r["passed"], r["reason"]), (4, True, "note"))


if __name__ == "__main__":
    unittest.main()
