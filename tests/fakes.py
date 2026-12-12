"""Test doubles for the Groq client: no network, no API key."""

from types import SimpleNamespace


class FakeGroq:
    """Mimics `client.chat.completions.create(...)`.

    `replies` is either a list of strings returned in order, or a callable
    `(kwargs) -> str` that builds a reply from the request.
    Every request is recorded in `self.calls`.
    """

    def __init__(self, replies):
        self._replies = replies
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if callable(self._replies):
            text = self._replies(kwargs)
        else:
            text = self._replies[len(self.calls) - 1]
        if isinstance(text, Exception):
            raise text
        usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15)
        message = SimpleNamespace(content=text)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)
