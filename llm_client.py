"""Shared Groq client, created lazily so tests and offline tools never need the SDK or a key."""

import os

_client = None


def get_client():
    """Return a process-wide Groq client, creating it on first use."""
    global _client
    if _client is None:
        from groq import Groq  # imported here so `import eval_runner` works without the SDK

        _client = Groq(api_key=os.environ.get("GROQ_API_KEY"))
    return _client


def set_client(client):
    """Swap in a client (used by tests to inject a fake)."""
    global _client
    _client = client
