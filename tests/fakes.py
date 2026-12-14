"""Test doubles for the Groq client: no network, no API key."""

from types import SimpleNamespace


class FakeGroq:
    """Mimics `client.chat.completions.create(...)`.

    `replies` is either a list of strings returned in order, or a callable
    `(kwargs) -> str` that builds a reply from the request.
    Every request is recorded in `self.calls`.

    `usage` (optional) is a dict, or a callable `(kwargs) -> dict`, with `prompt_tokens`,
    `completion_tokens` and an optional `reasoning_tokens`, which is placed under
    `completion_tokens_details` as Groq does. The default is 10 / 5 / 15 with no details.
    """

    def __init__(self, replies, usage=None):
        self._replies = replies
        self._usage = usage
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
        if self._usage is None:
            usage = SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15)
        else:
            u = self._usage(kwargs) if callable(self._usage) else self._usage
            usage = SimpleNamespace(prompt_tokens=u["prompt_tokens"],
                                    completion_tokens=u["completion_tokens"],
                                    total_tokens=u["prompt_tokens"] + u["completion_tokens"])
            if "reasoning_tokens" in u:
                usage.completion_tokens_details = SimpleNamespace(reasoning_tokens=u["reasoning_tokens"])
        message = SimpleNamespace(content=text)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)
