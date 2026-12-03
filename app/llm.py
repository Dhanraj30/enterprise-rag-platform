"""LLM providers behind one interface.

Text in, text out. Structured output (JSON) is requested in the prompt and parsed/validated by *our* code, so every
provider is interchangeable and the citation validator never trusts the model.

Providers:
- AnthropicProvider      official `anthropic` SDK (Claude). Default model claude-haiku-5-5: cheapest current Claude,
                         strong at grounded answers. Adaptive thinking is on by default on Haiku 5.5; we leave it
                         and keep effort low — the task is extractive, not reasoning-heavy.
- OpenAICompatProvider   one httpx client for every OpenAI-compatible endpoint: Groq, Gemini (OpenAI endpoint),
                         Ollama (local), OpenRouter. Only base_url, key and model differ.
- FakeLLMProvider        deterministic. Answers from evidence when the question overlaps it, abstains otherwise, and
                         can be scripted (`queue`) so tests can exercise invalid citations, bad JSON, etc.

All providers are async and raise LLMError on transport/HTTP failures so the service layer can map them to 502.
"""

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Protocol

import httpx

from app.config import Settings, get_settings

_WORD = re.compile(r"[a-z0-9]+")
_EVIDENCE = re.compile(r"^\[(\d+)\]\s+(.*?)\n(.*?)(?=\n\[\d+\]\s|\Z)", re.S | re.M)


class LLMError(RuntimeError):
    pass


class LLMNotConfigured(LLMError):
    pass


class LLMRateLimited(LLMError):
    """Provider said 429 and we exhausted our retries. `retry_after` is the provider's hint in seconds."""

    def __init__(self, message: str, retry_after: float) -> None:
        super().__init__(message)
        self.retry_after = retry_after


_RETRY_IN = re.compile(r"try again in ([0-9.]+)\s*(ms|s)", re.I)


def parse_retry_after(headers: dict | None, body: str) -> float:
    """Seconds to wait, from a Retry-After header or a 'try again in 11.75s' message; default 10 s."""
    if headers:
        ra = headers.get("retry-after") or headers.get("Retry-After")
        if ra:
            try:
                return max(0.5, float(ra))
            except ValueError:
                pass
    m = _RETRY_IN.search(body or "")
    if m:
        v = float(m.group(1))
        return max(0.5, v / 1000 if m.group(2).lower() == "ms" else v)
    return 10.0


@dataclass
class LLMResult:
    text: str
    model: str
    provider: str
    input_tokens: int
    output_tokens: int
    latency_ms: float
    # True when the provider stopped because it hit max_tokens. Reasoning models (gpt-oss, Claude with thinking)
    # spend output tokens on reasoning first, so a small budget can cut the JSON answer off mid-object.
    truncated: bool = False


class LLMProvider(Protocol):
    name: str
    model: str

    async def complete(self, system: str, user: str, *, max_tokens: int) -> LLMResult: ...


# --- Anthropic (official SDK) ---------------------------------------------------------------------


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str, model: str) -> None:
        import anthropic

        self._client = anthropic.AsyncAnthropic(api_key=api_key, max_retries=2, timeout=60.0)
        self._anthropic = anthropic
        self.model = model

    async def complete(self, system: str, user: str, *, max_tokens: int) -> LLMResult:
        t = time.perf_counter()
        try:
            response = await self._client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                # Stable system prompt first → cacheable prefix; the per-request evidence goes in the user turn.
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                output_config={"effort": "low"},
                messages=[{"role": "user", "content": user}],
            )
        except self._anthropic.RateLimitError as e:  # the SDK already retried (max_retries=2) with backoff
            retry_after = parse_retry_after(dict(e.response.headers) if e.response is not None else None, "")
            raise LLMRateLimited(f"anthropic rate limited: {e.message}", retry_after=retry_after) from e
        except self._anthropic.APIStatusError as e:
            raise LLMError(f"anthropic error {e.status_code}: {e.message}") from e
        except self._anthropic.APIConnectionError as e:
            raise LLMError(f"anthropic connection error: {e}") from e

        if response.stop_reason == "refusal":
            raise LLMError("anthropic refused the request")
        text = "".join(b.text for b in response.content if b.type == "text")
        return LLMResult(
            text=text,
            model=response.model,
            provider=self.name,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            latency_ms=(time.perf_counter() - t) * 1000,
            truncated=response.stop_reason == "max_tokens",
        )


# --- OpenAI-compatible (Groq, Gemini, Ollama, OpenRouter) -----------------------------------------


class OpenAICompatProvider:
    def __init__(self, name: str, base_url: str, api_key: str | None, model: str) -> None:
        self.name = name
        self.model = model
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.AsyncClient(base_url=base_url.rstrip("/"), headers=headers, timeout=60.0)

    # Free tiers enforce tight tokens-per-minute limits (Groq: 8,000 TPM on gpt-oss-120b). On 429 we wait for the
    # provider's hint and retry a couple of times before giving up, so a burst of questions degrades to "slower"
    # instead of "failed". Capped so a request never hangs for long; the caller gets LLMRateLimited after that.
    MAX_429_RETRIES = 2
    MAX_WAIT_SECONDS = 30.0

    async def complete(self, system: str, user: str, *, max_tokens: int) -> LLMResult:
        import asyncio

        t = time.perf_counter()
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens,
            "temperature": 0,
        }
        attempt = 0
        while True:
            try:
                resp = await self._client.post("/chat/completions", json=body)
            except httpx.HTTPError as e:
                raise LLMError(f"{self.name} connection error: {e}") from e
            if resp.status_code == 429:
                wait = parse_retry_after(dict(resp.headers), resp.text)
                if attempt >= self.MAX_429_RETRIES or wait > self.MAX_WAIT_SECONDS:
                    raise LLMRateLimited(f"{self.name} rate limited: {resp.text[:200]}", retry_after=wait)
                attempt += 1
                await asyncio.sleep(wait)
                continue
            if resp.status_code >= 400:
                raise LLMError(f"{self.name} error {resp.status_code}: {resp.text[:300]}")
            break
        data = resp.json()
        try:
            choice = data["choices"][0]
            text = choice["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as e:
            raise LLMError(f"{self.name} unexpected response shape: {str(data)[:300]}") from e
        usage = data.get("usage") or {}
        return LLMResult(
            text=text,
            model=data.get("model", self.model),
            provider=self.name,
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
            latency_ms=(time.perf_counter() - t) * 1000,
            truncated=choice.get("finish_reason") == "length",
        )


# --- Fake (tests, offline dev) ---------------------------------------------------------------------


@dataclass
class FakeLLMProvider:
    """Deterministic stand-in.

    Default behaviour: find the evidence block with the most word overlap with the question. If it shares at least
    `min_overlap` content words, answer with its first sentence and cite it; otherwise abstain.
    Scripted behaviour: anything pushed to `queue` is returned verbatim (FIFO) — for testing the validator.
    """

    name: str = "fake"
    model: str = "fake-1"
    min_overlap: int = 2
    queue: list[str] = field(default_factory=list)
    calls: int = 0
    on_call: Callable[[str, str], None] | None = None

    async def complete(self, system: str, user: str, *, max_tokens: int) -> LLMResult:
        self.calls += 1
        if self.on_call:
            self.on_call(system, user)
        if self.queue:
            text = self.queue.pop(0)
        else:
            text = self._answer(user)
        return LLMResult(
            text=text,
            model=self.model,
            provider=self.name,
            input_tokens=len(user) // 4,
            output_tokens=len(text) // 4,
            latency_ms=0.1,
        )

    def _answer(self, user: str) -> str:
        user = user.split("\nEVIDENCE>>>")[0]  # only the evidence block, not the prompt's closing instruction
        qm = re.search(r"Question:\s*(.*)", user)
        question = qm.group(1) if qm else ""
        qwords = {w for w in _WORD.findall(question.lower()) if len(w) > 3}
        best_n, best_overlap, best_text = None, 0, ""
        for m in _EVIDENCE.finditer(user):
            n, body = int(m.group(1)), m.group(3)
            words = set(_WORD.findall(body.lower()))
            overlap = len(qwords & words)
            if overlap > best_overlap:
                best_n, best_overlap, best_text = n, overlap, body
        if best_n is None or best_overlap < self.min_overlap:
            return (
                '{"answer": "I could not find sufficient evidence in the available documents.", '
                '"citations": [], "abstain": true, "confidence": "low"}'
            )
        first = re.split(r"(?<=[.!?])\s", best_text.strip().split("\n\n")[-1].strip())[0][:300].replace('"', "'")
        return f'{{"answer": "{first} [{best_n}]", "citations": [{best_n}], "abstain": false, "confidence": "high"}}'


# --- factory ---------------------------------------------------------------------------------------


def build_provider(s: Settings) -> LLMProvider:
    p = s.llm_provider
    if p == "fake":
        return FakeLLMProvider()
    if p == "anthropic":
        if not s.anthropic_api_key:
            raise LLMNotConfigured("LLM_PROVIDER=anthropic but ANTHROPIC_API_KEY is not set")
        return AnthropicProvider(api_key=s.anthropic_api_key, model=s.llm_model or "claude-haiku-5-5")
    if p == "groq":
        if not s.groq_api_key:
            raise LLMNotConfigured("LLM_PROVIDER=groq but GROQ_API_KEY is not set")
        return OpenAICompatProvider(
            "groq", "https://api.groq.com/openai/v1", s.groq_api_key, s.llm_model or "openai/gpt-oss-120b"
        )
    if p == "gemini":
        if not s.gemini_api_key:
            raise LLMNotConfigured("LLM_PROVIDER=gemini but GEMINI_API_KEY is not set")
        return OpenAICompatProvider(
            "gemini",
            "https://generativelanguage.googleapis.com/v1beta/openai",
            s.gemini_api_key,
            s.llm_model or "gemini-3.5-flash-lite",  # 2.5-flash-lite is retired for new users (checked 2026-12-04)
        )
    if p == "ollama":
        return OpenAICompatProvider(
            "ollama", s.llm_base_url or "http://localhost:11434/v1", None, s.llm_model or "llama3.1:8b"
        )
    if p == "openai_compat":
        if not s.llm_base_url:
            raise LLMNotConfigured("LLM_PROVIDER=openai_compat needs LLM_BASE_URL")
        return OpenAICompatProvider("openai_compat", s.llm_base_url, s.llm_api_key, s.llm_model or "")
    raise LLMNotConfigured(f"unknown LLM_PROVIDER {p!r}")


@lru_cache
def get_llm_provider() -> LLMProvider:
    return build_provider(get_settings())


def estimate_cost_usd(s: Settings, provider: str, input_tokens: int, output_tokens: int) -> float | None:
    """Cost per query, when a price is known. Anthropic Haiku 5.5 list price is the default for that provider;
    others are free tiers / local (0) unless LLM_INPUT_USD_PER_M / LLM_OUTPUT_USD_PER_M are set."""
    inp, out = s.llm_input_usd_per_m, s.llm_output_usd_per_m
    if inp is None and provider == "anthropic":
        inp, out = 0.10, 0.50  # claude-haiku-5-5 list price (≤100K-token prompts), checked 2026-12
    if inp is None:
        return None
    return round(input_tokens / 1e6 * inp + output_tokens / 1e6 * (out or 0.0), 6)
