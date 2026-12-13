"""Slice 11 acceptance tests: stop cleanly on Groq rate limits and resume from the cache.

Every test runs offline with tests.fakes.FakeGroq. Test names carry the acceptance
criterion they cover (a1 ... a11) so the wiki page can cite them.
"""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import eval_runner
import llm_client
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


if __name__ == "__main__":
    unittest.main()
