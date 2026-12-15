"""Groq access for the eval: a lazily created client, retries on rate limits, and an answer cache.

Nothing here talks to the network at import time, so tests and offline tools run
without the Groq SDK or an API key.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path

_client = None

DEFAULT_CACHE_DIR = Path(".cache/answers")
MAX_ATTEMPTS = 5
BASE_DELAY_S = 2.0
MAX_WAIT_S = 120  # a 429 asking for a longer wait stops the run instead of sleeping


def get_client():
    """Return a process-wide Groq client, creating it on first use."""
    global _client
    if _client is None:
        from groq import Groq  # imported here so `import eval_runner` works without the SDK

        _client = Groq(api_key=os.environ.get("GROQ_API_KEY"))
    return _client


def set_client(client):
    """Swap in a client (tests inject a fake; None resets to the real one)."""
    global _client
    _client = client


class ModelUnavailable(RuntimeError):
    """The provider does not serve this model (retired, renamed or no access)."""

    def __init__(self, model: str, detail: str = ""):
        super().__init__(f"Model '{model}' is not available on Groq: {detail}".rstrip(": "))
        self.model = model


class RateLimitExhausted(RuntimeError):
    """Groq's rate limit is used up: retrying now will not help, so the run should stop."""

    def __init__(self, model: str, retry_after: float | None = None):
        wait = f"retry after {retry_after:g}s" if retry_after is not None else "wait unknown"
        super().__init__(f"Rate limit reached for model '{model}' ({wait})")
        self.model = model
        self.retry_after = retry_after


def _is_model_unavailable(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    text = str(exc)
    return status == 404 or "model_not_found" in text


# Closed reasoning blocks, and one cut off by the token limit (no closing tag).
_THINK = re.compile(r"<think>.*?(?:</think>\s*|\Z)", re.S)


def model_params(model: str) -> dict:
    """Per-model request parameters from config.MODEL_PARAMS (matched by id prefix)."""
    import config

    for prefix, params in getattr(config, "MODEL_PARAMS", {}).items():
        if model.startswith(prefix):
            return dict(params)
    return {}


@dataclass
class ChatResult:
    text: str
    latency_ms: int | None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None   # includes reasoning tokens
    cached: bool = False
    reasoning_tokens: int | None = None    # part of completion_tokens; None when not reported
    finish_reason: str | None = None       # "stop", "length" (hit max_tokens), ...; None when not reported


def _is_retryable(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "response", None), "status_code", None)
    if status == 429 or (isinstance(status, int) and status >= 500):
        return True
    name = type(exc).__name__
    return name in {"RateLimitError", "APIConnectionError", "APITimeoutError", "InternalServerError"}


def _is_rate_limit(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "response", None), "status_code", None)
    return status == 429 or type(exc).__name__ == "RateLimitError"


def _retry_after(exc: Exception) -> float | None:
    headers = getattr(getattr(exc, "response", None), "headers", None) or {}
    try:
        value = headers.get("retry-after")
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def cache_key(**request) -> str:
    """Stable hash of everything that determines a completion."""
    blob = json.dumps(request, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class AnswerCache:
    """One JSON file per request hash under `root`. Safe to delete at any time."""

    def __init__(self, root: Path | str = DEFAULT_CACHE_DIR):
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        return self.root / key[:2] / f"{key}.json"

    def get(self, key: str) -> ChatResult | None:
        path = self._path(key)
        if not path.exists():
            return None
        data = json.loads(path.read_text())
        data["cached"] = True
        return ChatResult(**data)

    def put(self, key: str, result: ChatResult) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(result)
        data["cached"] = False
        path.write_text(json.dumps(data, ensure_ascii=False))


def chat(
    model: str,
    messages: list[dict],
    *,
    temperature: float = 0.0,
    max_tokens: int = 512,
    cache: AnswerCache | None = None,
    cache_salt: str = "",
    params: dict | None = None,
    sleep=time.sleep,
) -> ChatResult:
    """One chat completion, with cache lookup and retry on rate limits / transient errors.

    `cache_salt` separates repeated runs of the same config (e.g. run 1, 2, 3 for the
    stability check) so they do not all come back from the cache. `params` adds or overrides
    the per-model request parameters from config.MODEL_PARAMS (e.g. reasoning_effort).
    """
    extra = {**model_params(model), **(params or {})}
    key = None
    if cache is not None:
        key = cache_key(model=model, messages=messages, temperature=temperature,
                        max_tokens=max_tokens, salt=cache_salt, **({"params": extra} if extra else {}))
        hit = cache.get(key)
        if hit is not None:
            return hit

    for attempt in range(1, MAX_ATTEMPTS + 1):
        t0 = time.perf_counter()
        try:
            response = get_client().chat.completions.create(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                **extra,
            )
            break
        except Exception as exc:  # noqa: BLE001 - SDK raises many types; filtered below
            if _is_model_unavailable(exc):
                raise ModelUnavailable(model, str(exc)) from exc
            if _is_rate_limit(exc):
                wait = _retry_after(exc)
                if attempt == MAX_ATTEMPTS or (wait is not None and wait > MAX_WAIT_S):
                    raise RateLimitExhausted(model, wait) from exc
                sleep(wait or BASE_DELAY_S * 2 ** (attempt - 1))
                continue
            if attempt == MAX_ATTEMPTS or not _is_retryable(exc):
                raise
            delay = _retry_after(exc) or BASE_DELAY_S * 2 ** (attempt - 1)
            sleep(delay)

    latency_ms = round((time.perf_counter() - t0) * 1000)
    usage = getattr(response, "usage", None)
    choice = response.choices[0]
    result = ChatResult(
        text=_THINK.sub("", choice.message.content or "").strip(),
        latency_ms=latency_ms,
        prompt_tokens=getattr(usage, "prompt_tokens", None),
        completion_tokens=getattr(usage, "completion_tokens", None),
        reasoning_tokens=getattr(getattr(usage, "completion_tokens_details", None), "reasoning_tokens", None),
        finish_reason=getattr(choice, "finish_reason", None),
    )
    if cache is not None:
        cache.put(key, result)
    return result
