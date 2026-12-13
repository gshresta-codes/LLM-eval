"""Slice 11 acceptance tests: stop cleanly on Groq rate limits and resume from the cache.

Every test runs offline with tests.fakes.FakeGroq. Test names carry the acceptance
criterion they cover (a1 ... a11) so the wiki page can cite them.
"""

import unittest
from types import SimpleNamespace

import llm_client
from tests.fakes import FakeGroq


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


if __name__ == "__main__":
    unittest.main()
