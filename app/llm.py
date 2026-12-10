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

Streaming (note 09): `stream()` is an async generator that yields
    LLMDelta("")            once, as soon as the provider accepted the request (HTTP 200) — lets the API "peek"
                            before committing to a 200 response, so 429/5xx still become proper HTTP errors
    LLMProgress(pieces, chars) while the model reasons (hidden thinking): cumulative counts only — the reasoning
                            text itself is never passed on (it is unvalidated and may restate evidence verbatim)
    LLMDelta(text) …        pieces of the model's visible output, in order
    LLMResult               last: the full text, token usage, truncation flag — exactly what complete() returns

Tracing (note 12): callers use `traced_complete` / `traced_stream`, which wrap any provider in one `chat {model}`
span with the OpenTelemetry GenAI attributes (provider, model, token usage, finish reason) and, for streams, the
time to the first answer token. Prompt and answer text are never put in the span.
"""

import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Protocol

import httpx
from opentelemetry import trace

from app import tracing
from app.config import Settings, get_settings

log = logging.getLogger(__name__)

_WORD = re.compile(r"[a-z0-9]+")
_EVIDENCE = re.compile(r"^\[(\d+)\]\s+(.*?)\n(.*?)(?=\n\[\d+\]\s|\Z)", re.S | re.M)


_JSON_BLOCK = re.compile(r"\{.*\}", re.S)


def parse_model_json(text: str) -> dict | None:
    """Tolerant JSON extraction: models sometimes wrap JSON in prose or code fences."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[4:] if text.lower().startswith("json") else text
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass
    m = _JSON_BLOCK.search(text)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None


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


@dataclass
class LLMDelta:
    """A piece of streamed model output. The first one is always empty: 'the provider accepted the request'."""

    text: str


@dataclass
class LLMProgress:
    """The model is reasoning before it answers. Cumulative counts so far, never the reasoning text (note 09)."""

    pieces: int
    chars: int


StreamEvent = LLMDelta | LLMProgress | LLMResult  # what LLMProvider.stream() yields


class LLMProvider(Protocol):
    name: str
    model: str

    async def complete(self, system: str, user: str, *, max_tokens: int) -> LLMResult: ...

    def stream(self, system: str, user: str, *, max_tokens: int) -> AsyncGenerator[StreamEvent, None]: ...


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
            response = await self._client.messages.create(**self._params(system, user, max_tokens))
        except self._anthropic.RateLimitError as e:  # the SDK already retried (max_retries=2) with backoff
            retry_after = parse_retry_after(dict(e.response.headers) if e.response is not None else None, "")
            raise LLMRateLimited(f"anthropic rate limited: {e.message}", retry_after=retry_after) from e
        except self._anthropic.APIStatusError as e:
            raise LLMError(f"anthropic error {e.status_code}: {e.message}") from e
        except self._anthropic.APIConnectionError as e:
            raise LLMError(f"anthropic connection error: {e}") from e

        return self._result(response, t)

    def _params(self, system: str, user: str, max_tokens: int) -> dict:
        return {
            "model": self.model,
            "max_tokens": max_tokens,
            # Stable system prompt first → cacheable prefix; the per-request evidence goes in the user turn.
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "output_config": {"effort": "low"},
            "messages": [{"role": "user", "content": user}],
        }

    async def stream(self, system: str, user: str, *, max_tokens: int) -> AsyncGenerator[StreamEvent, None]:
        t = time.perf_counter()
        try:
            async with self._client.messages.stream(**self._params(system, user, max_tokens)) as stream:
                yield LLMDelta("")  # request accepted
                pieces = chars = 0
                async for event in stream:
                    if event.type == "text":
                        yield LLMDelta(event.text)
                    elif event.type == "thinking":  # only when the model thinks and the API returns thinking text
                        pieces, chars = pieces + 1, chars + len(event.thinking)
                        yield LLMProgress(pieces, chars)
                response = await stream.get_final_message()
        except self._anthropic.RateLimitError as e:
            retry_after = parse_retry_after(dict(e.response.headers) if e.response is not None else None, "")
            raise LLMRateLimited(f"anthropic rate limited: {e.message}", retry_after=retry_after) from e
        except self._anthropic.APIStatusError as e:
            raise LLMError(f"anthropic error {e.status_code}: {e.message}") from e
        except self._anthropic.APIConnectionError as e:
            raise LLMError(f"anthropic connection error: {e}") from e
        yield self._result(response, t)

    def _result(self, response, t: float) -> LLMResult:  # noqa: ANN001 — anthropic.types.Message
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

    def _body(self, system: str, user: str, max_tokens: int) -> dict:
        return {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens,
            "temperature": 0,
        }

    async def _backoff_or_raise(self, attempt: int, headers: dict, body_text: str) -> None:
        wait = parse_retry_after(headers, body_text)
        if attempt >= self.MAX_429_RETRIES or wait > self.MAX_WAIT_SECONDS:
            raise LLMRateLimited(f"{self.name} rate limited: {body_text[:200]}", retry_after=wait)
        log.warning("%s rate limited (429); retry %d in %.1fs", self.name, attempt + 1, wait)
        tracing.event("llm.rate_limited", attempt=attempt + 1, retry_in_s=round(wait, 2))
        await asyncio.sleep(wait)

    async def complete(self, system: str, user: str, *, max_tokens: int) -> LLMResult:
        t = time.perf_counter()
        body = self._body(system, user, max_tokens)
        attempt = 0
        while True:
            try:
                resp = await self._client.post("/chat/completions", json=body)
            except httpx.HTTPError as e:
                raise LLMError(f"{self.name} connection error: {e}") from e
            if resp.status_code == 429:
                await self._backoff_or_raise(attempt, dict(resp.headers), resp.text)
                attempt += 1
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

    async def stream(self, system: str, user: str, *, max_tokens: int) -> AsyncGenerator[StreamEvent, None]:
        """Server-sent events from /chat/completions with stream=true. `delta.content` is the answer; reasoning
        models (gpt-oss on Groq) also stream `delta.reasoning`, which is thinking: only counted (LLMProgress).
        Usage arrives in the last chunk (`stream_options.include_usage`; Groq also mirrors it under `x_groq`),
        Gemini repeats it in every chunk — we keep the last one seen."""
        t = time.perf_counter()
        body = self._body(system, user, max_tokens) | {"stream": True, "stream_options": {"include_usage": True}}
        attempt = 0
        while True:
            rate_limited: tuple[dict, str] | None = None
            try:
                async with self._client.stream("POST", "/chat/completions", json=body) as resp:
                    if resp.status_code == 429:  # back off AFTER leaving this block: don't hold the connection
                        rate_limited = (dict(resp.headers), (await resp.aread()).decode(errors="replace"))
                    elif resp.status_code >= 400:
                        text = (await resp.aread()).decode(errors="replace")
                        raise LLMError(f"{self.name} error {resp.status_code}: {text[:300]}")
                    else:
                        yield LLMDelta("")  # accepted: the caller may now commit to a 200 response
                        parts: list[str] = []
                        usage: dict = {}
                        model = self.model
                        finish: str | None = None
                        r_pieces = r_chars = 0
                        async for line in resp.aiter_lines():
                            if not line.startswith("data:"):
                                continue  # blank separators, ": keep-alive" comments
                            payload = line[5:].strip()
                            if payload == "[DONE]":
                                break
                            try:
                                chunk = json.loads(payload)
                            except json.JSONDecodeError as e:
                                raise LLMError(f"{self.name} sent a malformed stream chunk: {payload[:120]}") from e
                            if chunk.get("error"):
                                raise LLMError(f"{self.name} stream error: {str(chunk['error'])[:300]}")
                            usage = chunk.get("usage") or (chunk.get("x_groq") or {}).get("usage") or usage
                            model = chunk.get("model") or model
                            for choice in chunk.get("choices") or []:
                                finish = choice.get("finish_reason") or finish
                                delta = choice.get("delta") or {}
                                # `reasoning` (Groq, Ollama) / `reasoning_content` (vLLM): count it, never forward it
                                thought = delta.get("reasoning") or delta.get("reasoning_content")
                                if thought:
                                    r_pieces, r_chars = r_pieces + 1, r_chars + len(thought)
                                    yield LLMProgress(r_pieces, r_chars)
                                piece = delta.get("content")
                                if piece:
                                    parts.append(piece)
                                    yield LLMDelta(piece)
                        yield LLMResult(
                            text="".join(parts),
                            model=model,
                            provider=self.name,
                            input_tokens=int(usage.get("prompt_tokens") or 0),
                            output_tokens=int(usage.get("completion_tokens") or 0),
                            latency_ms=(time.perf_counter() - t) * 1000,
                            truncated=finish == "length",
                        )
                        return
            except httpx.HTTPError as e:
                raise LLMError(f"{self.name} connection error: {e}") from e
            assert rate_limited is not None
            await self._backoff_or_raise(attempt, *rate_limited)
            attempt += 1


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

    fail_mid_stream: bool = False  # tests: raise LLMError after the first piece of output
    reasoning: str = ""  # tests: "think" this text (as LLMProgress counts) before answering

    async def stream(self, system: str, user: str, *, max_tokens: int) -> AsyncGenerator[StreamEvent, None]:
        result = await self.complete(system, user, max_tokens=max_tokens)
        yield LLMDelta("")
        for i in range(0, len(self.reasoning), 5):
            yield LLMProgress(i // 5 + 1, min(i + 5, len(self.reasoning)))
        for i in range(0, len(result.text), 7):  # small uneven pieces, like a real tokenizer stream
            if self.fail_mid_stream and i > 0:
                raise LLMError("fake provider dropped the stream")
            yield LLMDelta(result.text[i : i + 7])
        yield result

    def _answer(self, user: str) -> str:
        user = user.split("\nEND-EVIDENCE-")[0]  # only the evidence block, not the prompt's closing instruction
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


# --- tracing wrappers ------------------------------------------------------------------------------------------


def _request_attrs(llm: LLMProvider, system: str, user: str, max_tokens: int) -> dict:
    # gen_ai.* = OpenTelemetry GenAI semantic conventions, so any tracing backend knows these are LLM calls.
    # gen_ai.system is the older name of gen_ai.provider.name; both are set for older backends.
    return {
        "gen_ai.operation.name": "chat",
        "gen_ai.provider.name": llm.name,
        "gen_ai.system": llm.name,
        "gen_ai.request.model": llm.model,
        "gen_ai.request.max_tokens": max_tokens,
        "gen_ai.request.temperature": 0,
        "llm.prompt_chars": len(system) + len(user),  # a length, never the prompt itself
    }


def _record_result(span: trace.Span, r: LLMResult) -> None:
    span.set_attributes(
        {
            "gen_ai.response.model": r.model,
            "gen_ai.usage.input_tokens": r.input_tokens,
            "gen_ai.usage.output_tokens": r.output_tokens,
            "gen_ai.response.finish_reasons": ["length" if r.truncated else "stop"],
            "llm.output_chars": len(r.text),
        }
    )


async def traced_complete(llm: LLMProvider, system: str, user: str, *, max_tokens: int) -> LLMResult:
    with tracing.span(f"chat {llm.model}", kind="client", **_request_attrs(llm, system, user, max_tokens)) as sp:
        r = await llm.complete(system, user, max_tokens=max_tokens)
        _record_result(sp, r)
        return r


async def traced_stream(
    llm: LLMProvider, system: str, user: str, *, max_tokens: int
) -> AsyncGenerator[StreamEvent, None]:
    """`llm.stream()` inside one span. The span is current only while we wait for the next event (attach and detach
    in the same step), never across a `yield`: a context attached inside a generator and detached after the consumer
    has moved on (or from the cleanup task on disconnect) corrupts the context of whoever runs next."""
    span = tracing.tracer.start_span(
        f"chat {llm.model}", kind=trace.SpanKind.CLIENT, attributes=_request_attrs(llm, system, user, max_tokens)
    )
    inner = llm.stream(system, user, max_tokens=max_tokens)
    t = time.perf_counter()
    first_reasoning = first_text = False
    finished = False
    try:
        while True:
            with trace.use_span(span, end_on_exit=False):
                try:
                    ev = await anext(inner)
                except StopAsyncIteration:
                    break
            ms = round((time.perf_counter() - t) * 1000, 1)
            if isinstance(ev, LLMResult):
                _record_result(span, ev)
                finished = True
            elif isinstance(ev, LLMProgress) and not first_reasoning:
                first_reasoning = True
                span.add_event("first_reasoning", {"ms": ms})
            elif isinstance(ev, LLMDelta):
                if not ev.text:
                    span.add_event("accepted", {"ms": ms})  # the provider returned 200 and started the stream
                elif not first_text:
                    first_text = True
                    span.set_attribute("llm.time_to_first_token_ms", ms)
                    span.add_event("first_token", {"ms": ms})
            if isinstance(ev, LLMProgress):
                span.set_attribute("llm.reasoning_chars", ev.chars)
            yield ev
    finally:
        if not finished:
            span.set_attribute("llm.cancelled", True)  # client left / error: the provider may still bill
        await inner.aclose()
        span.end()
