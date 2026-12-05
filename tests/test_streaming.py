"""Streaming answers (note 09): the incremental JSON/marker parser, and POST /ask/stream end to end with the fake LLM.

httpx's ASGITransport buffers the whole response, so these tests check the event *sequence*, not timing; the live
time-to-first-text measurement is in note 09. Client disconnects are tested by driving the response body directly.
"""

import json
import random

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app import cache, db, worker
from app.auth import TenantContext
from app.config import get_settings
from app.generation.service import strip_invalid_markers
from app.generation.streaming import AnswerTextStreamer, sse
from app.llm import FakeLLMProvider, LLMDelta, LLMProgress, LLMRateLimited, LLMResult, get_llm_provider
from app.models import ApiKey, QueryLog, Role, Tenant
from app.routers.ask import ask_stream
from app.schemas import AskRequest
from tests.conftest import TenantFixture

LEAVE = (
    b"Classification: Internal\n\n# Leave policy\n\n## Annual leave\n\nEmployees receive 24 days of annual leave "
    b"each financial year.\n\n## Carry-over\n\nUp to 8 days of annual leave may be carried over; "
    b"they expire on 30 June.\n"
)
Q = "How many days of annual leave do employees receive?"


@pytest.fixture
def fake_llm() -> FakeLLMProvider:
    llm = get_llm_provider()
    assert isinstance(llm, FakeLLMProvider)
    llm.queue.clear()
    llm.calls = 0
    llm.fail_mid_stream = False
    llm.reasoning = ""
    yield llm
    llm.fail_mid_stream = False
    llm.reasoning = ""


def stream_all(streamer: AnswerTextStreamer, raw: str, cuts: list[int]) -> str:
    out, prev = [], 0
    for c in [*cuts, len(raw)]:
        out.append(streamer.feed(raw[prev:c]))
        prev = c
    out.append(streamer.flush())
    return "".join(out)


# --- unit: AnswerTextStreamer -----------------------------------------------------------------------------------


def test_streamer_extracts_the_answer_string_from_split_json() -> None:
    raw = '{"abstain": false, "answer": "Leave is 24 days.\\nCarry over 8.", "citations": [1]}'
    for cut in range(1, len(raw)):  # every possible split point, including inside the key and the escape
        s = AnswerTextStreamer({1})
        assert stream_all(s, raw, [cut]) == "Leave is 24 days.\nCarry over 8."
        assert s.done


def test_streamer_decodes_unicode_escapes_and_surrogate_pairs_across_pieces() -> None:
    answer = 'Café ☕ 😀 "quoted"'
    raw = json.dumps({"answer": answer}, ensure_ascii=True)  # é, ☕, 😀, \"
    for cut in range(1, len(raw)):
        assert stream_all(AnswerTextStreamer(set()), raw, [cut]) == answer


def test_streamer_drops_invalid_markers_and_never_shows_half_a_marker() -> None:
    s = AnswerTextStreamer({1, 2})
    shown = [s.feed('{"answer": "24 days [1'), s.feed("] and 8 days [7"), s.feed("]. See [2]"), s.feed('."}')]
    # " [1" is held until it is known to be a valid marker; "days" until the word ends (it could become an email)
    assert shown[0] == "24 "
    assert "[7" not in "".join(shown)
    assert "".join(shown) + s.flush() == "24 days [1] and 8 days. See [2]."
    assert s.dropped == [7]


def test_streamer_keeps_brackets_that_are_not_markers() -> None:
    raw = '{"answer": "see [FAQ] and [12 tips"}'
    assert stream_all(AnswerTextStreamer(set()), raw, [14, 15, 24]) == "see [FAQ] and [12 tips"


def test_streamed_text_equals_the_final_stripped_answer_for_random_splits() -> None:
    answer = 'Leave is 24 days [1] [9] — see FAQ [see below] and carry-over [4]. Café ☕ "q"\nnext [2][3]'
    valid = {1, 2, 3}
    rng = random.Random(7)
    for ensure_ascii in (True, False):
        raw = json.dumps({"answer": answer, "citations": [1, 2, 3]}, ensure_ascii=ensure_ascii)
        for _ in range(200):
            cuts = sorted(rng.sample(range(1, len(raw)), rng.randint(1, 12)))
            assert stream_all(AnswerTextStreamer(valid), raw, cuts) == strip_invalid_markers(answer, valid)


def test_sse_frames_are_single_line_json() -> None:
    frame = sse("delta", {"text": "a\nb"})
    assert frame == 'event: delta\ndata: {"text": "a\\nb"}\n\n'


# --- /ask/stream end to end ------------------------------------------------------------------------------------------


def parse_sse(body: str) -> list[tuple[str, dict]]:
    events = []
    for frame in body.split("\n\n"):
        if not frame.strip():
            continue
        lines = dict(line.split(": ", 1) for line in frame.split("\n"))
        events.append((lines["event"], json.loads(lines["data"])))
    return events


async def seed(client: AsyncClient, t: dict[str, TenantFixture]) -> None:
    await client.post("/documents", headers=t["acme"].member, files={"file": ("leave.md", LEAVE, "text/markdown")})
    assert await worker.run_once() == 1


async def stream(client: AsyncClient, headers: dict, q: str = Q, **kw) -> list[tuple[str, dict]]:
    r = await client.post("/ask/stream", headers=headers, json={"question": q, **kw})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/event-stream")
    return parse_sse(r.text)


def deltas(events: list[tuple[str, dict]]) -> str:
    return "".join(d["text"] for e, d in events if e == "delta")


async def test_stream_sends_evidence_then_deltas_then_final(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await seed(client, tenants)
    events = await stream(client, tenants["acme"].member)
    names = [e for e, _ in events]
    assert names[0] == "evidence" and names[-1] == "final"
    assert set(names[1:-1]) == {"delta"} and len(names) > 3  # the answer arrived in several pieces
    evidence = events[0][1]["evidence"]
    assert evidence[0]["n"] == 1 and evidence[0]["document_title"] == "leave.md"
    final = events[-1][1]
    assert final["abstained"] is False and "24 days" in final["answer"]
    assert deltas(events) == final["answer"]  # what the user saw is what was validated
    assert final["citations"][0]["n"] == 1
    assert final["latency_ms"]["first_text"] <= final["latency_ms"]["total"]
    assert fake_llm.calls == 1
    async with db.SessionLocal() as s:  # type: ignore[misc]
        logs = (await s.scalars(select(QueryLog))).all()
    assert len(logs) == 1 and logs[0].abstained is False and logs[0].input_tokens > 0


async def test_invalid_markers_are_never_streamed(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await seed(client, tenants)
    fake_llm.queue.append(
        '{"answer": "Leave is 24 days [1] plus [7] carry-over.", "citations": [1, 7], "abstain": false, '
        '"confidence": "high"}'
    )
    events = await stream(client, tenants["acme"].member)
    final = events[-1][1]
    assert deltas(events) == "Leave is 24 days [1] plus carry-over." == final["answer"]
    assert final["dropped_citations"] == [7]


async def test_final_overrides_streamed_text_when_validation_abstains(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await seed(client, tenants)
    fake_llm.queue.append('{"answer": "Leave is 24 days [7].", "citations": [7], "abstain": false}')
    events = await stream(client, tenants["acme"].member)
    final = events[-1][1]
    assert deltas(events) == "Leave is 24 days."  # provisional text, marker already removed
    assert final["abstained"] is True and final["abstain_reason"] == "unsupported_answer"
    assert final["answer"] != deltas(events)  # the client must replace what it showed


async def test_stream_and_ask_share_the_answer_cache(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await seed(client, tenants)
    first = (await stream(client, tenants["acme"].member))[-1][1]
    again = await stream(client, tenants["acme"].member)
    assert [e for e, _ in again] == ["delta", "final"]  # replay: no evidence event, no LLM call
    assert again[-1][1]["cached"] is True and again[-1][1]["answer"] == first["answer"]
    r = await client.post("/ask", headers=tenants["acme"].member, json={"question": Q})
    assert r.json()["cached"] is True
    assert fake_llm.calls == 1


async def test_gate_abstention_is_replayed_without_calling_the_llm(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await seed(client, tenants)
    s = get_settings()
    old, s.abstain_min_score = s.abstain_min_score, 0.99
    try:
        events = await stream(client, tenants["acme"].member)
    finally:
        s.abstain_min_score = old
    assert [e for e, _ in events] == ["delta", "final"]
    assert events[-1][1]["abstain_reason"] == "weak_evidence"
    assert fake_llm.calls == 0


async def test_budget_exhaustion_is_a_real_429_not_a_stream(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await seed(client, tenants)
    s = get_settings()
    old, s.tenant_daily_token_budget = s.tenant_daily_token_budget, 1
    try:
        await stream(client, tenants["acme"].member)  # spends tokens
        r = await client.post("/ask/stream", headers=tenants["acme"].member, json={"question": "Annual leave days?"})
    finally:
        s.tenant_daily_token_budget = old
    assert r.status_code == 429 and "budget" in r.json()["detail"]
    assert int(r.headers["retry-after"]) > 0


async def test_provider_rate_limit_at_open_is_a_real_503(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed(client, tenants)

    async def refused(system: str, user: str, *, max_tokens: int):
        raise LLMRateLimited("busy", retry_after=2.5)
        yield  # pragma: no cover  (makes this an async generator)

    monkeypatch.setattr(fake_llm, "stream", refused)
    r = await client.post("/ask/stream", headers=tenants["acme"].member, json={"question": Q})
    assert r.status_code == 503 and r.headers["retry-after"] == "3"


async def test_provider_failure_mid_stream_ends_with_an_error_event(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await seed(client, tenants)
    fake_llm.fail_mid_stream = True
    events = await stream(client, tenants["acme"].member)  # status was already 200 when it failed
    assert events[0][0] == "evidence"
    assert events[-1] == ("error", {"status": 502, "detail": "LLM provider failed: fake provider dropped the stream"})
    assert "final" not in [e for e, _ in events]
    r = await client.post("/ask", headers=tenants["acme"].member, json={"question": Q})
    assert r.json()["cached"] is False  # the failure was not cached


async def test_client_disconnect_closes_the_provider_stream_and_is_logged(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed(client, tenants)
    closed: list[bool] = []

    async def slow_stream(system: str, user: str, *, max_tokens: int):
        try:
            yield LLMDelta("")
            for piece in ['{"answer": "Leave', " is 24", " days [1]", '."}']:
                yield LLMDelta(piece)
            yield LLMResult(text="", model="fake-1", provider="fake", input_tokens=1, output_tokens=1, latency_ms=1)
        finally:
            closed.append(True)

    monkeypatch.setattr(fake_llm, "stream", slow_stream)
    async with db.SessionLocal() as s:  # type: ignore[misc]
        tenant = await s.scalar(select(Tenant).where(Tenant.slug == "acme"))
        key = await s.scalar(select(ApiKey).where(ApiKey.tenant_id == tenant.id, ApiKey.role == Role.MEMBER))
        ctx = TenantContext(tenant_id=tenant.id, role=Role.MEMBER, api_key_id=key.id)
        resp = await ask_stream(tenant=ctx, session=s, body=AskRequest(question=Q))
    body = resp.body_iterator
    assert (await anext(body)).startswith("event: evidence")
    assert (await anext(body)).startswith("event: delta")  # the user is reading "Leave"…
    await body.aclose()  # …and closes the tab: Starlette stops iterating the response

    assert closed == [True]  # the provider stream was closed, so it stops generating
    async with db.SessionLocal() as s:  # type: ignore[misc]
        logs = (await s.scalars(select(QueryLog))).all()
    assert len(logs) == 1 and logs[0].abstain_reason == "client_disconnected"
    assert logs[0].input_tokens > 0  # estimated: usage never arrived
    assert await cache.tokens_used_today(ctx.tenant_id) > 0  # still counts against the budget


async def test_demo_page_is_served_with_a_strict_csp(client: AsyncClient) -> None:
    r = await client.get("/demo")
    assert r.status_code == 200 and "/demo/demo.js" in r.text
    assert "script-src 'self'" in r.headers["content-security-policy"]
    js = await client.get("/demo/demo.js")
    assert js.status_code == 200 and js.headers["content-type"].startswith("text/javascript")
    assert "innerHTML" not in js.text.replace("never innerHTML", "")  # model output is rendered as text only
    assert (await client.get("/demo/..%2Fconfig.py")).status_code == 404


# --- provider: OpenAI-compatible SSE parsing (Groq shape) ----------------------------------------------------------


def _groq_sse(*chunks: dict) -> bytes:
    return b"".join(f"data: {json.dumps(c)}\n\n".encode() for c in chunks) + b"data: [DONE]\n\n"


async def test_openai_compat_stream_forwards_content_not_reasoning_and_reads_usage() -> None:
    import httpx

    from app.llm import OpenAICompatProvider

    body = _groq_sse(
        {"model": "openai/gpt-oss-120b", "choices": [{"delta": {"role": "assistant", "content": ""}}]},
        {"choices": [{"delta": {"reasoning": "The user asks about leave"}}]},  # thinking: must not reach the user
        {"choices": [{"delta": {"content": '{"answer": "24 '}}]},
        {"choices": [{"delta": {"content": 'days [1]"}'}, "finish_reason": "stop"}]},
        {"choices": [], "x_groq": {"usage": {"prompt_tokens": 900, "completion_tokens": 40}}},
    )
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    p = OpenAICompatProvider("groq", "https://example.invalid/v1", "k", "openai/gpt-oss-120b")
    p._client = httpx.AsyncClient(base_url="https://example.invalid/v1", transport=httpx.MockTransport(handler))
    events = [ev async for ev in p.stream("sys", "user", max_tokens=100)]
    assert seen[0]["stream"] is True and seen[0]["stream_options"] == {"include_usage": True}
    assert isinstance(events[0], LLMDelta) and events[0].text == ""  # "accepted" marker
    assert [e for e in events if isinstance(e, LLMProgress)] == [LLMProgress(1, 25)]  # counted, not forwarded
    texts = [e.text for e in events if isinstance(e, LLMDelta)]
    assert "".join(texts) == '{"answer": "24 days [1]"}'
    result = events[-1]
    assert isinstance(result, LLMResult)
    assert (result.input_tokens, result.output_tokens, result.truncated) == (900, 40, False)
    assert result.text == '{"answer": "24 days [1]"}'


async def test_openai_compat_stream_retries_429_before_opening() -> None:
    import httpx

    from app.llm import OpenAICompatProvider

    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, json={"error": {"message": "try again in 10ms"}})
        return httpx.Response(200, content=_groq_sse({"choices": [{"delta": {"content": "ok"}}]}))

    p = OpenAICompatProvider("groq", "https://example.invalid/v1", "k", "m")
    p._client = httpx.AsyncClient(base_url="https://example.invalid/v1", transport=httpx.MockTransport(handler))
    events = [ev async for ev in p.stream("sys", "user", max_tokens=10)]
    assert len(calls) == 2 and isinstance(events[-1], LLMResult) and events[-1].text == "ok"


async def test_unexpected_failure_after_headers_is_an_error_event_not_a_silent_cut(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed(client, tenants)

    async def broken_finish(*args, **kwargs):
        raise RuntimeError("database went away")

    monkeypatch.setattr("app.routers.ask.finish_answer", broken_finish)
    events = await stream(client, tenants["acme"].member)
    assert events[0][0] == "evidence" and "delta" in [e for e, _ in events]
    assert events[-1] == ("error", {"status": 500, "detail": "internal error"})  # no internals leaked
    async with db.SessionLocal() as s:  # type: ignore[misc]
        assert (await s.scalars(select(QueryLog))).all() == []  # not mislabelled as client_disconnected


async def test_openai_compat_counts_reasoning_content_variant() -> None:
    import httpx

    from app.llm import OpenAICompatProvider

    body = _groq_sse(
        {"choices": [{"delta": {"reasoning_content": "abcd"}}]},
        {"choices": [{"delta": {"reasoning_content": "efgh"}}]},
        {"choices": [{"delta": {"content": "ok"}}]},
    )
    p = OpenAICompatProvider("vllm", "https://example.invalid/v1", None, "m")
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=body))
    p._client = httpx.AsyncClient(base_url="https://example.invalid/v1", transport=transport)
    events = [ev async for ev in p.stream("sys", "user", max_tokens=10)]
    assert [e for e in events if isinstance(e, LLMProgress)] == [LLMProgress(1, 4), LLMProgress(2, 8)]
    assert events[-1].text == "ok"


# --- thinking indicator -------------------------------------------------------------------------------------------


async def test_thinking_events_come_before_the_answer_and_never_carry_the_reasoning(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await seed(client, tenants)
    fake_llm.reasoning = "PRIVATE-THOUGHT: the evidence says 24 days, maybe mention carry-over. " * 3
    r = await client.post("/ask/stream", headers=tenants["acme"].member, json={"question": Q})
    events = parse_sse(r.text)
    names = [e for e, _ in events]
    assert names[0] == "evidence" and names[1] == "thinking" and names[-1] == "final"
    assert max(i for i, n in enumerate(names) if n == "thinking") < names.index("delta")  # stops when text starts
    assert all(set(d) == {"tokens"} and isinstance(d["tokens"], int) for e, d in events if e == "thinking")
    last_count = [d["tokens"] for e, d in events if e == "thinking"][-1]
    assert last_count == len(fake_llm.reasoning) // 4  # the final count is sent even though updates are throttled
    assert "PRIVATE-THOUGHT" not in r.text  # a count crosses the wire, never the reasoning itself
    assert deltas(events) == events[-1][1]["answer"]


async def test_no_thinking_events_without_reasoning(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await seed(client, tenants)
    assert "thinking" not in [e for e, _ in await stream(client, tenants["acme"].member)]


async def test_disconnect_during_thinking_charges_the_reasoning(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed(client, tenants)

    async def thinking_stream(system: str, user: str, *, max_tokens: int):
        yield LLMDelta("")
        yield LLMProgress(100, 400)  # 400 characters of hidden reasoning ≈ 100 tokens, billed by the provider
        yield LLMDelta('{"answer": "never reached"}')

    monkeypatch.setattr(fake_llm, "stream", thinking_stream)
    async with db.SessionLocal() as s:  # type: ignore[misc]
        tenant = await s.scalar(select(Tenant).where(Tenant.slug == "acme"))
        key = await s.scalar(select(ApiKey).where(ApiKey.tenant_id == tenant.id, ApiKey.role == Role.MEMBER))
        ctx = TenantContext(tenant_id=tenant.id, role=Role.MEMBER, api_key_id=key.id)
        resp = await ask_stream(tenant=ctx, session=s, body=AskRequest(question=Q))
    body = resp.body_iterator
    assert (await anext(body)).startswith("event: evidence")
    assert (await anext(body)) == 'event: thinking\ndata: {"tokens": 100}\n\n'
    await body.aclose()  # the user leaves while the model is still thinking
    async with db.SessionLocal() as s:  # type: ignore[misc]
        log = (await s.scalars(select(QueryLog))).one()
    assert log.abstain_reason == "client_disconnected" and log.output_tokens == 100
