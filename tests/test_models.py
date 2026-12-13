"""Slice 10 acceptance tests: model migration, fail-fast on retired models, model check."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import check_models
import ci_gate
import config
import eval_runner
import llm_client
from tests.fakes import FakeGroq

ROOT = Path(__file__).resolve().parent.parent


class NotFound(Exception):
    status_code = 404


GONE = NotFound("Error code: 404 - {'error': {'message': 'The model `x` does not exist or you do not "
                "have access to it.', 'code': 'model_not_found'}}")


class FakeClientMixin:
    def use_fake(self, replies):
        fake = FakeGroq(replies)
        llm_client.set_client(fake)
        self.addCleanup(llm_client.set_client, None)
        return fake


class TestConfig(unittest.TestCase):
    def test_no_retired_llama_models_configured(self):
        models = check_models.configured_models()
        self.assertFalse([m for m in models if m.startswith("llama-")], models)
        self.assertEqual(config.TARGET_MODEL, "openai/gpt-oss-120b")
        self.assertEqual(config.JUDGE_MODEL, "qwen/qwen3.8-27b")
        self.assertIn("openai/gpt-oss-20b", models)


class TestClient(FakeClientMixin, unittest.TestCase):
    def test_retired_model_raises_without_retrying(self):
        fake = self.use_fake([GONE, "never"])
        with self.assertRaises(llm_client.ModelUnavailable) as ctx:
            llm_client.chat("llama-3.3-70b-versatile", [], sleep=lambda s: None)
        self.assertEqual(len(fake.calls), 1)
        self.assertIn("llama-3.3-70b-versatile", str(ctx.exception))

    def test_reasoning_params_per_family(self):
        fake = self.use_fake(["a", "b", "c"])
        llm_client.chat("openai/gpt-oss-20b", [])
        llm_client.chat("qwen/qwen3.8-27b", [])
        llm_client.chat("other/model", [])
        self.assertEqual(fake.calls[0]["reasoning_effort"], "low")
        self.assertEqual(fake.calls[1]["reasoning_effort"], "none")
        self.assertNotIn("reasoning_effort", fake.calls[2])

    def test_unclosed_think_block_stripped(self):
        self.use_fake(["<think>reasoning cut off by the token lim"])
        self.assertEqual(llm_client.chat("qwen/qwen3.8-27b", []).text, "")

    def test_ceiling_system_sends_high_reasoning(self):
        import run_experiments
        import systems

        fake = self.use_fake(["A"] * 3)
        cfg = run_experiments.config_for(systems.get_system("gptoss120b-high"), {}, Path("x.json"), 0)
        self.assertEqual((cfg.reasoning_effort, cfg.max_tokens), ("high", 4096))
        llm_client.chat(cfg.model, [], params={"reasoning_effort": cfg.reasoning_effort})
        self.assertEqual(fake.calls[0]["reasoning_effort"], "high")

    def test_think_tags_stripped(self):
        self.use_fake(["<think>\nlet me reason\n</think>\n\nREASON: ok\nSCORE: 4"])
        self.assertEqual(llm_client.chat("qwen/qwen3.8-27b", []).text, "REASON: ok\nSCORE: 4")


class TestFailFast(FakeClientMixin, unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        items = [{"id": f"q{i}", "slice": "easy_factual", "split": "dev", "input": f"Q{i}?",
                  "expected": "A", "tags": []} for i in range(5)]
        (self.d / "dataset.json").write_text(json.dumps(items))

    def cfg(self, **kw):
        return eval_runner.RunConfig(dataset=str(self.d / "dataset.json"), out=str(self.d / "r.json"),
                                     use_cache=False, **kw)

    def test_run_stops_at_first_unavailable_model(self):
        fake = self.use_fake([GONE] * 5)
        with self.assertRaises(llm_client.ModelUnavailable):
            eval_runner.run_eval(self.cfg(scorer="exact_match"), quiet=True)
        self.assertEqual(len(fake.calls), 1)
        self.assertFalse((self.d / "r.json").exists())

    def test_run_stops_when_judge_is_unavailable(self):
        self.use_fake(lambda kw: (_ for _ in ()).throw(GONE) if kw["model"] == "judge-x" else "A")
        with self.assertRaises(llm_client.ModelUnavailable):
            eval_runner.run_eval(self.cfg(scorer="llm_judge", judge_model="judge-x"), quiet=True)

    def test_gate_reports_unavailable_model(self):
        self.use_fake([GONE] * 5)
        summary = self.d / "summary.md"
        argv = ["--dataset", str(self.d / "dataset.json"), "--out-dir", str(self.d / "out"),
                "--no-cache", "--summary", str(summary)]
        with mock.patch.dict("os.environ", {"GROQ_API_KEY": "x"}), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(ci_gate.main(argv), 1)
        self.assertIn("::error::Model", out.getvalue())
        self.assertIn("check_models.py", summary.read_text())


class TestCheckModels(unittest.TestCase):
    def test_flags_missing_models(self):
        configured = {"a": ["config.TARGET_MODEL"], "b": ["systems:x"]}
        rows = check_models.check(configured, {"a"})
        self.assertEqual([(r["model"], r["available"]) for r in rows], [("a", True), ("b", False)])
        text = check_models.render(rows)
        self.assertIn("1 configured model(s) are not usable", text)
        self.assertIn("| `b` | **NO** | systems:x |", text)

    def test_every_configured_model_has_a_user(self):
        for model, where in check_models.configured_models().items():
            self.assertTrue(where, model)

    def run_main(self, served):
        fake = SimpleNamespace(models=SimpleNamespace(
            list=lambda: SimpleNamespace(data=[SimpleNamespace(id=m) for m in served])))
        llm_client.set_client(fake)
        self.addCleanup(llm_client.set_client, None)
        with mock.patch.dict("os.environ", {"GROQ_API_KEY": "x"}), redirect_stdout(io.StringIO()) as out:
            code = check_models.main(["--summary", ""])
        return code, out.getvalue()

    def test_main_exit_codes(self):
        everything = set(check_models.configured_models())
        self.assertEqual(self.run_main(everything)[0], 0)
        code, out = self.run_main(everything - {"qwen/qwen3.8-27b"})
        self.assertEqual(code, 1)
        self.assertIn("::error::Model qwen/qwen3.8-27b", out)

    def test_probe_flags_rejected_params(self):
        class BadRequest(Exception):
            status_code = 400

        def reply(kw):
            if kw["model"] == "qwen/qwen3.8-27b":
                raise BadRequest("reasoning_effort 'none' is not supported")
            return "OK"
        llm_client.set_client(FakeGroq(reply))
        self.addCleanup(llm_client.set_client, None)
        rows = check_models.check({"qwen/qwen3.8-27b": ["j"], "openai/gpt-oss-20b": ["s"]},
                                  {"qwen/qwen3.8-27b", "openai/gpt-oss-20b"})
        check_models.probe(rows)
        self.assertEqual([r["available"] for r in rows], [False, True])
        self.assertIn("not supported", check_models.render(rows))

    def test_run_experiments_exits_on_unavailable_model(self):
        import run_experiments

        llm_client.set_client(FakeGroq([GONE] * 3))
        self.addCleanup(llm_client.set_client, None)
        with tempfile.TemporaryDirectory() as d, mock.patch.dict("os.environ", {"GROQ_API_KEY": "x"}), \
                redirect_stdout(io.StringIO()) as out:
            code = run_experiments.main(["--systems", "gptoss20b-minimal", "--runs", "1", "--split", "dev",
                                         "--out-dir", d, "--no-cache"])
        self.assertEqual(code, 1)
        self.assertIn("Stopped: Model 'openai/gpt-oss-20b'", out.getvalue())

    def test_weekly_workflow(self):
        wf = (ROOT / ".github" / "workflows" / "model-check.yml").read_text()
        self.assertIn('cron: "0 8 * * 1"', wf)
        self.assertIn("python check_models.py --probe", wf)
        self.assertIn("secrets.GROQ_API_KEY", wf)


if __name__ == "__main__":
    unittest.main()
