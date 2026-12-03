"""Provider 429 handling: honour Retry-After, retry a bounded number of times, surface 503 to API clients."""

import httpx
import pytest

from app.llm import LLMRateLimited, OpenAICompatProvider, parse_retry_after


def test_parse_retry_after_prefers_header_then_message_then_default() -> None:
    assert parse_retry_after({"retry-after": "7"}, "") == 7.0
    assert parse_retry_after(None, "Rate limit reached ... Please try again in 11.7525s. Need more?") == pytest.approx(
        11.7525
    )
    assert parse_retry_after(None, "try again in 850ms") == pytest.approx(0.85)
    assert parse_retry_after(None, "no hint here") == 10.0


async def test_openai_compat_retries_on_429_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, json={"error": {"message": "try again in 10ms"}})
        return httpx.Response(
            200,
            json={
                "model": "m",
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 1},
            },
        )

    p = OpenAICompatProvider("test", "https://example.invalid/v1", "k", "m")
    p._client = httpx.AsyncClient(base_url="https://example.invalid/v1", transport=httpx.MockTransport(handler))
    res = await p.complete("sys", "user", max_tokens=10)
    assert res.text == "ok" and len(calls) == 2


async def test_openai_compat_gives_up_after_bounded_retries() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"retry-after": "1"}, json={"error": {"message": "busy"}})

    p = OpenAICompatProvider("test", "https://example.invalid/v1", "k", "m")
    p._client = httpx.AsyncClient(base_url="https://example.invalid/v1", transport=httpx.MockTransport(handler))
    p.MAX_429_RETRIES = 1
    with pytest.raises(LLMRateLimited) as ei:
        await p.complete("sys", "user", max_tokens=10)
    assert ei.value.retry_after == 1.0


async def test_openai_compat_does_not_wait_longer_than_cap() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"retry-after": "600"}, json={"error": {"message": "daily quota"}})

    p = OpenAICompatProvider("test", "https://example.invalid/v1", "k", "m")
    p._client = httpx.AsyncClient(base_url="https://example.invalid/v1", transport=httpx.MockTransport(handler))
    with pytest.raises(LLMRateLimited) as ei:  # immediately: 600 s > MAX_WAIT_SECONDS, no sleep
        await p.complete("sys", "user", max_tokens=10)
    assert ei.value.retry_after == 600.0
