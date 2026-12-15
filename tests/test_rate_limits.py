"""Slice 11 acceptance tests: stop cleanly on Groq rate limits and resume from the cache.

Every test runs offline with tests.fakes.FakeGroq. Test names carry the acceptance
criterion they cover (a1 ... a11) so the wiki page can cite them.
"""

import ast
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import agreement
import ci_gate
import eval_runner
import llm_client
import run_experiments
from tests.fakes import FakeGroq

ITEMS = [
    {"id": f"q{i}", "slice": "easy_factual", "split": "test", "input": f"Question {i}?",
     "expected": f"Answer{i}", "tags": []}
    for i in range(1, 6)
]
JUDGE_OK = "REASON: matches\nVERDICT: CORRECT"


class RateLimited(Exception):
    """A 429 like the Groq SDK raises; `retry_after` goes into the response headers."""

    status_code = 429

    def __init__(self, msg="rate limited", retry_after=None):
        super().__init__(msg)
        headers = {} if retry_after is None else {"retry-after": str(retry_after)}
        self.response = SimpleNamespace(headers=headers)


class ServerError(Exception):
    status_code = 503


class FakeClientMixin:
    def use_fake(self, replies):
        fake = FakeGroq(replies)
        llm_client.set_client(fake)
        self.addCleanup(llm_client.set_client, None)
        return fake


class TestClientRateLimits(FakeClientMixin, unittest.TestCase):
    def test_a1_long_retry_after_raises_at_once(self):
        fake = self.use_fake([RateLimited(retry_after=3600), "never"])
        sleeps = []
        with self.assertRaises(llm_client.RateLimitExhausted) as ctx:
            llm_client.chat("groq/some-model", [], sleep=sleeps.append)
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(sleeps, [])
        self.assertIn("groq/some-model", str(ctx.exception))
        self.assertIn("3600", str(ctx.exception))
        self.assertEqual(ctx.exception.model, "groq/some-model")
        self.assertEqual(ctx.exception.retry_after, 3600.0)
        self.assertIsInstance(ctx.exception.__cause__, RateLimited)

    def test_a2_five_429s_without_header_raise_after_backoff(self):
        fake = self.use_fake([RateLimited()] * 5)
        sleeps = []
        with self.assertRaises(llm_client.RateLimitExhausted) as ctx:
            llm_client.chat("m", [], sleep=sleeps.append)
        self.assertEqual(len(fake.calls), 5)
        self.assertEqual(sleeps, [2, 4, 8, 16])
        self.assertIsNone(ctx.exception.retry_after)
        self.assertIn("wait unknown", str(ctx.exception))

    def test_a2_rate_limit_error_type_name_counts(self):
        class RateLimitError(Exception):
            pass

        self.use_fake([RateLimitError("x")] * 5)
        with self.assertRaises(llm_client.RateLimitExhausted):
            llm_client.chat("m", [], sleep=lambda s: None)

    def test_a2_status_on_response_counts(self):
        err = Exception("x")
        err.response = SimpleNamespace(status_code=429, headers={"retry-after": "600"})
        fake = self.use_fake([err, "never"])
        with self.assertRaises(llm_client.RateLimitExhausted):
            llm_client.chat("m", [], sleep=lambda s: None)
        self.assertEqual(len(fake.calls), 1)

    def test_a3_short_retry_after_is_retried(self):
        fake = self.use_fake([RateLimited(retry_after=3), "ok"])
        sleeps = []
        result = llm_client.chat("m", [], sleep=sleeps.append)
        self.assertEqual(result.text, "ok")
        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(sleeps, [3.0])

    def test_a3_retry_after_at_max_wait_is_retried(self):
        self.use_fake([RateLimited(retry_after=llm_client.MAX_WAIT_S), "ok"])
        sleeps = []
        self.assertEqual(llm_client.chat("m", [], sleep=sleeps.append).text, "ok")
        self.assertEqual(sleeps, [float(llm_client.MAX_WAIT_S)])

    def test_a4_server_errors_reraise_original(self):
        fake = self.use_fake([ServerError("unavailable")] * 5)
        with self.assertRaises(ServerError) as ctx:
            llm_client.chat("m", [], sleep=lambda s: None)
        self.assertNotIsInstance(ctx.exception, llm_client.RateLimitExhausted)
        self.assertEqual(len(fake.calls), 5)


class TempDirMixin:
    """A temp folder with a dataset and an isolated answer cache (never the repo's .cache/)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.dataset = self.dir / "dataset.json"
        self.dataset.write_text(json.dumps(ITEMS))
        cache_dir = self.dir / "cache"
        patcher = mock.patch("eval_runner.AnswerCache", lambda: llm_client.AnswerCache(cache_dir))
        patcher.start()
        self.addCleanup(patcher.stop)


def is_answer_call(kw) -> bool:
    return "VERDICT" not in kw["messages"][-1]["content"]


class TestRunnerRateLimits(TempDirMixin, FakeClientMixin, unittest.TestCase):
    def cfg(self, **kw):
        base = dict(dataset=str(self.dataset), out=str(self.dir / "r.json"), scorer="exact_match")
        base.update(kw)
        return eval_runner.RunConfig(**base)

    def test_a5_answer_rate_limit_stops_run_without_result_file(self):
        def reply(kw):
            if "Question 3" in kw["messages"][-1]["content"]:
                return RateLimited(retry_after=3600)
            return "Answer"
        fake = self.use_fake(reply)
        with self.assertRaises(llm_client.RateLimitExhausted):
            eval_runner.run_eval(self.cfg(), quiet=True)
        self.assertFalse((self.dir / "r.json").exists())
        self.assertEqual(len(fake.calls), 3)
        # Answers from before the stop stay cached: a re-run makes no call for q1, q2.
        fake2 = self.use_fake(lambda kw: "Answer")
        out = eval_runner.run_eval(self.cfg(), quiet=True)
        self.assertEqual([r["cached"] for r in out["results"]], [True, True, False, False, False])
        self.assertEqual(len(fake2.calls), 3)

    def test_a5_judge_rate_limit_stops_run_without_result_file(self):
        def reply(kw):
            return "Answer" if is_answer_call(kw) else RateLimited(retry_after=3600)
        self.use_fake(reply)
        with self.assertRaises(llm_client.RateLimitExhausted):
            eval_runner.run_eval(self.cfg(scorer="llm_judge", judge_mode="binary"), quiet=True)
        self.assertFalse((self.dir / "r.json").exists())

    def test_a6_error_kind_on_rows(self):
        def reply(kw):
            if "Question 2" in kw["messages"][-1]["content"]:
                return ValueError("bad request")
            return "Answer1"
        self.use_fake(reply)
        out = eval_runner.run_eval(self.cfg(), quiet=True)
        kinds = {r["id"]: r["error_kind"] for r in out["results"]}
        self.assertEqual(kinds, {"q1": None, "q2": "model_error", "q3": None, "q4": None, "q5": None})
        saved = json.loads((self.dir / "r.json").read_text())
        self.assertEqual(saved["results"][1]["error_kind"], "model_error")

    def test_a6_scorer_exception_gives_scorer_error(self):
        self.use_fake(lambda kw: "Answer")
        with mock.patch("eval_runner.scorers.score", side_effect=RuntimeError("parse crash")):
            out = eval_runner.run_eval(self.cfg(), quiet=True)
        self.assertEqual({r["error_kind"] for r in out["results"]}, {"scorer_error"})

    def test_req12_eval_runner_main_returns_3(self):
        self.use_fake([RateLimited(retry_after=3600)])
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "test"}), contextlib.redirect_stdout(buf):
            code = eval_runner.main(["--dataset", str(self.dataset), "--scorer", "exact_match",
                                     "--out", str(self.dir / "r.json")])
        self.assertEqual(code, 3)
        self.assertIn("Rate limit reached", buf.getvalue())
        self.assertFalse((self.dir / "r.json").exists())


SYS1, SYS2 = "gptoss20b-minimal", "gptoss120b-default"
SYS2_MODEL = "openai/gpt-oss-120b"


class TestExperimentResume(TempDirMixin, FakeClientMixin, unittest.TestCase):
    def main(self, *extra, systems=(SYS1, SYS2)):
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "test"}), contextlib.redirect_stdout(buf):
            code = run_experiments.main([
                "--name", "exp", "--out-dir", str(self.dir / "runs"), "--dataset", str(self.dataset),
                "--scorer", "exact_match", "--systems", *systems, *extra])
        return code, buf.getvalue()

    @property
    def exp_dir(self):
        return self.dir / "runs" / "exp"

    def manifest(self):
        return json.loads((self.exp_dir / "manifest.json").read_text())

    def stop_partway(self):
        """Run 1: system 2 is rate-limited on its third item."""
        def reply(kw):
            if kw["model"] == SYS2_MODEL and "Question 3" in kw["messages"][-1]["content"]:
                return RateLimited(retry_after=3600)
            return "Answer"
        self.use_fake(reply)
        return self.main()

    def test_a7_stop_writes_incomplete_manifest_and_returns_3(self):
        code, out = self.stop_partway()
        self.assertEqual(code, run_experiments.EXIT_RATE_LIMITED)
        self.assertEqual(code, 3)
        self.assertIn("Re-run the same command", out)
        manifest = self.manifest()
        self.assertFalse(manifest["complete"])
        self.assertEqual(manifest["stopped_at"]["system"], SYS2)
        self.assertEqual(manifest["stopped_at"]["run_index"], 0)
        self.assertIn("3600", manifest["stopped_at"]["error"])
        self.assertEqual([f["system"] for f in manifest["files"]], [SYS1])
        self.assertTrue((self.exp_dir / f"{SYS1}__run0.json").exists())
        self.assertFalse((self.exp_dir / f"{SYS2}__run0.json").exists())

    def test_a8_rerun_resumes_from_cache_and_completes(self):
        self.stop_partway()
        fake = self.use_fake(lambda kw: "Answer")
        code, out = self.main()
        self.assertEqual(code, 0)
        manifest = self.manifest()
        self.assertTrue(manifest["complete"])
        self.assertIsNone(manifest["stopped_at"])
        self.assertEqual([f["system"] for f in manifest["files"]], [SYS1, SYS2])
        self.assertIn(f"{SYS1}: exists, skipped", out)
        # Only system 2's uncached items (q3, q4, q5) reach the API.
        self.assertEqual(len(fake.calls), 3)
        self.assertEqual({c["model"] for c in fake.calls}, {SYS2_MODEL})
        rows = json.loads((self.exp_dir / f"{SYS2}__run0.json").read_text())["results"]
        self.assertEqual([r["cached"] for r in rows], [True, True, False, False, False])

    def test_a8_complete_run_writes_complete_manifest(self):
        self.use_fake(lambda kw: "Answer")
        code, _ = self.main()
        self.assertEqual(code, 0)
        self.assertTrue(self.manifest()["complete"])
        self.assertIsNone(self.manifest()["stopped_at"])

    def write_old_file(self, actual_for_q2):
        rows = [{"id": i["id"], "actual": "Answer", "score_result": {"passed": False}} for i in ITEMS]
        rows[1]["actual"] = actual_for_q2
        self.exp_dir.mkdir(parents=True, exist_ok=True)
        (self.exp_dir / f"{SYS1}__run0.json").write_text(
            json.dumps({"total": len(rows), "results": rows}))

    def test_a9_old_style_file_with_missing_answer_is_redone(self):
        self.write_old_file(None)
        fake = self.use_fake(lambda kw: "Answer")
        code, out = self.main(systems=(SYS1,))
        self.assertEqual(code, 0)
        self.assertIn("redoing", out)
        self.assertEqual(len(fake.calls), len(ITEMS))
        rows = json.loads((self.exp_dir / f"{SYS1}__run0.json").read_text())["results"]
        self.assertTrue(all(r["error_kind"] is None for r in rows))

    def test_a9_keep_errors_skips_old_style_file(self):
        self.write_old_file(None)
        fake = self.use_fake(lambda kw: "Answer")
        code, out = self.main("--keep-errors", systems=(SYS1,))
        self.assertEqual(code, 0)
        self.assertIn("kept (--keep-errors)", out)
        self.assertEqual(len(fake.calls), 0)

    def test_a9_clean_file_is_skipped_with_and_without_keep_errors(self):
        self.write_old_file("Answer")
        fake = self.use_fake(lambda kw: "Answer")
        for extra in ((), ("--keep-errors",)):
            code, out = self.main(*extra, systems=(SYS1,))
            self.assertEqual(code, 0)
            self.assertIn(f"{SYS1}: exists, skipped", out)
        self.assertEqual(len(fake.calls), 0)

    def test_a9_force_redoes_clean_file(self):
        self.write_old_file("Answer")
        fake = self.use_fake(lambda kw: "Answer")
        self.main("--force", "--no-cache", systems=(SYS1,))
        self.assertEqual(len(fake.calls), len(ITEMS))

    def test_a9_is_complete(self):
        ok = {"actual": "a", "error_kind": None}
        self.assertTrue(run_experiments.is_complete({"results": [ok]}))
        self.assertTrue(run_experiments.is_complete({"results": [{"actual": "a"}]}))
        self.assertFalse(run_experiments.is_complete({"results": [ok, {"actual": None}]}))
        self.assertFalse(run_experiments.is_complete(
            {"results": [ok, {"actual": None, "error_kind": "model_error"}]}))
        self.assertFalse(run_experiments.is_complete(
            {"results": [ok, {"actual": "a", "error_kind": "scorer_error"}]}))


class TestGateAndAgreement(FakeClientMixin, unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        (self.d / "dataset.json").write_text(json.dumps(
            [{**i, "split": "dev", "must_include": [i["expected"]]} for i in ITEMS]))
        cache_dir = self.d / "cache"
        for target in ("eval_runner.AnswerCache", "agreement.AnswerCache"):
            patcher = mock.patch(target, lambda: llm_client.AnswerCache(cache_dir))
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a10_ci_gate_rate_limit_fails_without_gate_json(self):
        self.use_fake(lambda kw: RateLimited(retry_after=3600))
        baseline = self.d / "baseline.json"
        summary = self.d / "summary.md"
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "test"}), contextlib.redirect_stdout(buf):
            code = ci_gate.main([
                "--dataset", str(self.d / "dataset.json"), "--canaries", str(self.d / "none.json"),
                "--baseline", str(baseline), "--out-dir", str(self.d / "out"),
                "--summary", str(summary), "--update-baseline"])
        self.assertEqual(code, 1)
        out = buf.getvalue()
        self.assertIn("::error::", out)
        self.assertIn("rate limit", out.lower())
        self.assertIn("**FAILED**: Groq rate limit reached", out)
        self.assertIn("not a regression", summary.read_text())
        self.assertFalse((self.d / "out" / "gate.json").exists())
        self.assertFalse(baseline.exists())

    def test_a11_agreement_judge_rate_limit_leaves_verdicts_unchanged(self):
        sample = {"experiment": "x", "dataset": str(self.d / "dataset.json"),
                  "items": [{"sample_id": f"s{n}", "id": i["id"], "actual": "Answer"}
                            for n, i in enumerate(ITEMS)]}
        (self.d / "sample.json").write_text(json.dumps(sample))
        verdicts = self.d / "judge_verdicts.json"
        verdicts.write_text('{"earlier-setup": {"s0": {"passed": true}}}\n')
        before = verdicts.read_bytes()
        # The first setup finishes two items, then the limit runs out.
        replies = iter([JUDGE_OK, JUDGE_OK])
        self.use_fake(lambda kw: next(replies, RateLimited(retry_after=3600)))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = agreement.main(["--dir", str(self.d), "judge"])
        self.assertEqual(code, 3)
        self.assertIn("Re-run", buf.getvalue())
        self.assertIn("cached", buf.getvalue())
        self.assertEqual(verdicts.read_bytes(), before)

    def test_agreement_bias_rate_limit_returns_3_and_writes_nothing(self):
        sample = {"experiment": "x", "dataset": str(self.d / "dataset.json"),
                  "items": [{"sample_id": f"s{n}", "id": i["id"], "actual": "Answer"}
                            for n, i in enumerate(ITEMS)]}
        (self.d / "sample.json").write_text(json.dumps(sample))
        meta = {f"s{n}": {"system": "a", "model": "openai/gpt-oss-20b"} for n in range(len(ITEMS))}
        (self.d / "sample_meta.json").write_text(json.dumps(meta))
        replies = iter(["SCORE: 4", "SCORE: 4"])
        self.use_fake(lambda kw: next(replies, RateLimited(retry_after=3600)))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = agreement.main(["--dir", str(self.d), "bias"])
        self.assertEqual(code, 3)
        self.assertIn("Re-run", buf.getvalue())
        self.assertFalse((self.d / "bias.json").exists())
        self.assertNotIn("Rate limit reached: Rate limit reached", buf.getvalue())

    def test_model_probe_rate_limit_is_not_unavailable(self):
        import check_models

        self.use_fake(lambda kw: RateLimited(retry_after=3600))
        rows = check_models.check({"qwen/qwen3.8-27b": ["config.JUDGE_MODEL"]}, {"qwen/qwen3.8-27b"})
        check_models.probe(rows)
        self.assertTrue(rows[0]["available"])
        self.assertIn("not probed: rate limit reached", check_models.render(rows))
        self.assertIn("All configured models are available", check_models.render(rows))


ROOT = Path(__file__).resolve().parent.parent
CHANGED_FILES = ["llm_client.py", "eval_runner.py", "run_experiments.py", "ci_gate.py", "agreement.py",
                 "check_models.py", "scripts/sync_wiki.py",
                 "tests/test_harness.py", "tests/test_rate_limits.py"]


def unused_imports(path: Path) -> list[str]:
    """Imported names never referenced in the module (what ruff F401 flags)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.ImportFrom) and node.module == "__future__":
                continue
            for alias in node.names:
                name = alias.asname or alias.name.split(".")[0]
                imported[name] = node.lineno
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    return [f"{path.name}:{line} {name}" for name, line in imported.items() if name not in used]


class TestDocsAndLint(unittest.TestCase):
    def test_a13_no_unused_imports_in_changed_files(self):
        problems = [p for f in CHANGED_FILES for p in unused_imports(ROOT / f)]
        self.assertEqual(problems, [])

    def test_a14_readme_wiki_and_home(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for text in ("--keep-errors", "code **3**", "Re-run the same command"):
            self.assertIn(text, readme)
        page = (ROOT / "docs" / "wiki" / "Slice-11-Rate-Limits.md").read_text(encoding="utf-8")
        for heading in ("## What changed", "## Acceptance criteria", "## Open points"):
            self.assertIn(heading, page)
        names = [n for n in dir(TestClientRateLimits) + dir(TestRunnerRateLimits) + dir(TestExperimentResume)
                 + dir(TestGateAndAgreement) if n.startswith("test_a")]
        self.assertGreaterEqual(len(names), 11)
        for name in names:
            self.assertIn(f"`{name}`", page)
        home = (ROOT / "docs" / "wiki" / "Home.md").read_text(encoding="utf-8")
        self.assertIn("|Slice-11-Rate-Limits]]", home)


if __name__ == "__main__":
    unittest.main()
