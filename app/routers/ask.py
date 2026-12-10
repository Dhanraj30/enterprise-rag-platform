"""POST /ask and POST /ask/stream: grounded answer with citations, or an abstention.

/ask        rate limit → answer cache (Redis) → [miss] retrieve → budget check → LLM → validate → cache → JSON.
/ask/stream the same pipeline, but the answer text is sent while the model writes it, as Server-Sent Events
            (note 09):

    event: evidence  {"evidence": [{n, document_title, section_path, page_number, content_date, origin}], ...}
    event: thinking  {"tokens": 120}        (0..n times, ≤ every 150 ms, before the first delta: the model is
                                             reasoning; an estimated token count, never the reasoning text)
    event: delta     {"text": "…"}          (0..n times; concatenated, they are the provisional answer)
    event: final     {…same JSON as /ask…}  (authoritative: validated answer, citations, conflicts, usage)
    event: error     {"status": 502|503, "detail": "…"}   (instead of `final` if the model fails mid-stream)

Exactly one of `final` / `error` ends every stream. `evidence` is sent only when the model is called (not for cache
hits or gate abstentions, which replay the stored answer as one `delta` + `final`).

Everything that can fail with a proper HTTP status — auth, rate limit, budget, the provider refusing the request —
happens BEFORE the 200 + headers go out: the endpoint waits for the provider to accept the stream (the first,
empty `LLMDelta`) and only then returns the StreamingResponse. After that the status is fixed at 200, so a later
failure can only be reported in-band, as an `error` event.
"""

import logging
import time

import anyio
from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app import cache, db, tracing
from app.auth import TenantContext
from app.config import get_settings
from app.deps import DbSession
from app.generation.prompts import SYSTEM_PROMPT
from app.generation.service import (
    AnswerResult,
    BudgetExceeded,
    abandon_answer,
    allowed_contacts,
    answer_question,
    check_budget,
    finish_answer,
    log_cache_hit,
    prepare_answer,
)
from app.generation.streaming import AnswerTextStreamer, sse
from app.llm import (
    LLMDelta,
    LLMError,
    LLMNotConfigured,
    LLMProgress,
    LLMProvider,
    LLMRateLimited,
    LLMResult,
    get_llm_provider,
    traced_stream,
)
from app.ratelimit import AskLimitedTenant
from app.schemas import (
    AskRequest,
    AskResponse,
    CitationOut,
    ConflictClaimOut,
    ConflictOut,
    ContextTraceOut,
    ExcludedOut,
    MultiPartOut,
)

router = APIRouter(tags=["ask"])
log = logging.getLogger(__name__)

# Do not cache results that came from a transient failure; the next attempt may succeed.
_UNCACHEABLE_REASONS = {"truncated_model_output", "unparseable_model_output", "client_disconnected"}


# --- shared helpers -------------------------------------------------------------------------------------------


def _llm() -> LLMProvider:
    try:
        return get_llm_provider()
    except LLMNotConfigured as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e)) from e


def _http_error(e: Exception) -> HTTPException:
    """Budget and provider failures → the HTTP status a client can act on."""
    if isinstance(e, BudgetExceeded):
        return HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"{e}; resets at 00:00 UTC",
            headers={"Retry-After": str(cache.seconds_until_utc_midnight())},
        )
    if isinstance(e, LLMRateLimited):
        # Upstream quota, not an upstream fault: tell the client when to retry instead of reporting a broken gateway.
        return HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "LLM provider is rate limiting us; retry shortly",
            headers={"Retry-After": str(max(1, int(e.retry_after + 0.999)))},
        )
    return HTTPException(status.HTTP_502_BAD_GATEWAY, f"LLM provider failed: {e}")


async def _cached(
    session: AsyncSession, tenant: TenantContext, body: AskRequest, model: str, t0: float
) -> tuple[str, AskResponse | None]:
    """Cache key = tenant + ACL scope + corpus version + normalised question + mode + top_k + model."""
    with tracing.span("cache.lookup") as sp:
        cv = await cache.corpus_version(tenant.tenant_id)
        key = cache.answer_key(tenant, cv, question=body.question, mode=body.mode, top_k=body.top_k, model=model)
        hit = await cache.get_answer(key)
        sp.set_attributes({"hit": hit is not None, "corpus_version": cv})
    if hit is None:
        return key, None
    total_ms = (time.perf_counter() - t0) * 1000
    await log_cache_hit(session, tenant, body.question, body.mode, hit, total_ms)
    hit["cached"] = True
    hit["usage"] = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
    hit["latency_ms"] = {"retrieval": 0.0, "llm": 0.0, "total": round(total_ms, 1)}
    if not body.include_trace:
        hit["context"] = None
    return key, AskResponse(**hit)


def _multi_part(r: AnswerResult) -> MultiPartOut | None:
    p = r.plan
    if not (p.signals or p.queries or p.error):
        return None
    return MultiPartOut(
        signals=p.signals,
        reranked=p.reranked,
        search_queries=p.queries,
        planner_tokens=p.input_tokens + p.output_tokens,
        planner_error=p.error,
    )


def to_response(r: AnswerResult) -> AskResponse:
    return AskResponse(
        question=r.question,
        answer=r.answer,
        abstained=r.abstained,
        abstain_reason=r.abstain_reason,
        confidence=r.confidence,
        citations=[
            CitationOut(
                n=c.n,
                chunk_id=c.chunk_id,
                document_id=c.document_id,
                document_title=c.document_title,
                section_path=c.section_path,
                page_number=c.page_number,
                excerpt=c.excerpt,
            )
            for c in r.citations
        ],
        dropped_citations=r.dropped_citations,
        flagged_evidence=r.flagged_evidence,
        removed_links=r.removed_links,
        conflicts=[
            ConflictOut(
                topic=k.topic,
                claims=[
                    ConflictClaimOut(value=c.value, n=c.n, document_title=c.document_title, content_date=c.content_date)
                    for c in k.claims
                ],
                resolved_by=k.resolved_by,
            )
            for k in r.conflicts
        ],
        context=ContextTraceOut(
            included=[e.n for e in r.context.included],
            included_titles=[
                f"[{e.n}] {e.document_title}"
                + (f" › {e.section_path}" if e.section_path else "")
                + (" (corroboration)" if e.origin == "corroboration" else "")
                for e in r.context.included
            ],
            excluded=[ExcludedOut(document_title=x.document_title, reason=x.reason) for x in r.context.excluded],
            budget_tokens=r.context.budget_tokens,
            used_tokens=r.context.used_tokens,
            multi_part=_multi_part(r),
        ),
        provider=r.provider,
        model=r.model,
        usage={"input_tokens": r.input_tokens, "output_tokens": r.output_tokens, "cost_usd": r.cost_usd},
        latency_ms={"retrieval": round(r.retrieval_ms, 1), "llm": round(r.llm_ms, 1), "total": round(r.total_ms, 1)},
        cached=False,
    )


async def _store(key: str, r: AnswerResult, response: AskResponse) -> None:
    """Cache (always with the trace, so a later caller asking for it gets it). Only when an LLM actually answered or
    deliberately abstained; zero-token gate abstentions are cheap to recompute and not worth a slot."""
    if r.provider is not None and r.abstain_reason not in _UNCACHEABLE_REASONS:
        await cache.set_answer(key, response.model_dump(mode="json"), get_settings().answer_cache_ttl_seconds)


# --- POST /ask ------------------------------------------------------------------------------------------------


@router.post("/ask", response_model=AskResponse)
async def ask(tenant: AskLimitedTenant, session: DbSession, body: AskRequest) -> AskResponse:
    t0 = time.perf_counter()
    llm = _llm()
    key, hit = await _cached(session, tenant, body, llm.model, t0)
    if hit is not None:
        return hit

    try:
        r = await answer_question(session, tenant, body.question, llm=llm, mode=body.mode, top_k=body.top_k)  # type: ignore[arg-type]
    except (BudgetExceeded, LLMError) as e:
        raise _http_error(e) from e

    response = to_response(r)
    await _store(key, r, response)
    if not body.include_trace:
        response.context = None
    return response


# --- POST /ask/stream -----------------------------------------------------------------------------------------

_SSE_HEADERS = {"X-Accel-Buffering": "no"}  # nginx and similar proxies: do not buffer the event stream
THINKING_EVERY_S = 0.15  # Groq streams ~300 reasoning pieces in under a second; the UI needs a few updates, not 300


def _replay(response: AskResponse) -> StreamingResponse:
    """A finished answer (cache hit, gate abstention) in the streaming format: one delta, then final."""

    async def events():
        yield sse("delta", {"text": response.answer})
        yield sse("final", response.model_dump(mode="json"))

    return StreamingResponse(events(), media_type="text/event-stream", headers=_SSE_HEADERS)


@router.post("/ask/stream", response_class=StreamingResponse)
async def ask_stream(tenant: AskLimitedTenant, session: DbSession, body: AskRequest) -> StreamingResponse:
    t0 = time.perf_counter()
    llm = _llm()
    key, hit = await _cached(session, tenant, body, llm.model, t0)
    if hit is not None:
        return _replay(hit)

    try:  # the query planner (if on) checks the budget before its own LLM call
        prep = await prepare_answer(session, tenant, body.question, mode=body.mode, top_k=body.top_k, llm=llm)  # type: ignore[arg-type]
    except BudgetExceeded as e:
        raise _http_error(e) from e
    if isinstance(prep, AnswerResult):  # weak-evidence gate: no LLM call, already logged
        response = to_response(prep)
        if not body.include_trace:
            response.context = None
        return _replay(response)

    try:
        await check_budget(tenant)
    except BudgetExceeded as e:
        raise _http_error(e) from e

    # Open the provider stream and wait for its first event: that is where a 429/5xx from the provider shows up.
    # Until we return, we can still answer with a real status code; afterwards only an `error` event is possible.
    upstream = traced_stream(llm, SYSTEM_PROMPT, prep.user_prompt, max_tokens=get_settings().max_answer_tokens)
    try:
        await anext(upstream)
    except LLMError as e:
        await upstream.aclose()
        raise _http_error(e) from e

    # The request session holds a pooled connection (retrieval opened a transaction). The model may write for
    # seconds; do not keep a database connection idle for that long. finish_answer gets a fresh session.
    await session.close()

    valid = {e.n for e in prep.trace.included}
    streamer = AnswerTextStreamer(valid, allowed_contacts(prep.trace))
    t_llm = time.perf_counter()

    async def events():
        raw: list[str] = []  # everything the model wrote, for abandon_answer's token estimate
        first_text_ms: float | None = None
        result: LLMResult | None = None
        progress: LLMProgress | None = None
        last_thinking: float | None = None
        sent_tokens: int | None = None  # last count sent in a `thinking` event
        ended = False  # the outcome is recorded: finish_answer ran, or an `error` event was sent
        try:
            yield sse(
                "evidence",
                {
                    "evidence": [
                        {
                            "n": e.n,
                            "document_title": e.document_title,
                            "section_path": e.section_path,
                            "page_number": e.page_number,
                            "content_date": e.content_date,
                            "origin": e.origin,
                        }
                        for e in prep.trace.included
                    ],
                    "retrieval_ms": round(prep.retrieval_ms, 1),
                },
            )
            try:
                async for ev in upstream:
                    if isinstance(ev, LLMResult):
                        result = ev
                        continue
                    if isinstance(ev, LLMProgress):  # hidden reasoning: show that work is happening, not what
                        progress, now = ev, time.perf_counter()
                        if first_text_ms is None and (last_thinking is None or now - last_thinking >= THINKING_EVERY_S):
                            last_thinking, sent_tokens = now, ev.chars // 4
                            yield sse("thinking", {"tokens": sent_tokens})
                        continue
                    assert isinstance(ev, LLMDelta)
                    raw.append(ev.text)
                    text = streamer.feed(ev.text)
                    if text:
                        if first_text_ms is None:
                            first_text_ms = (time.perf_counter() - prep.t0) * 1000
                            if progress and progress.chars // 4 != sent_tokens:  # throttling hid the final count
                                yield sse("thinking", {"tokens": progress.chars // 4})
                        yield sse("delta", {"text": text})
            except LLMError as e:
                err = _http_error(e)
                ended = True
                yield sse("error", {"status": err.status_code, "detail": err.detail})
                return
            if tail := streamer.flush():
                yield sse("delta", {"text": tail})
            if result is None:  # a provider stream that ended without its result: treat like a broken stream
                ended = True
                yield sse("error", {"status": 502, "detail": "LLM provider stream ended early"})
                return

            assert db.SessionLocal is not None
            # The answer is complete: validate, count, log and cache it even if the client leaves right now.
            with anyio.CancelScope(shield=True):
                async with db.tenant_session(tenant.tenant_id) as s2:
                    r = await finish_answer(s2, tenant, prep, result)
                ended = True
                response = to_response(r)
                if first_text_ms is not None:
                    response.latency_ms["first_text"] = round(first_text_ms, 1)
                await _store(key, r, response)
            if not body.include_trace:
                response.context = None
            yield sse("final", response.model_dump(mode="json"))
        except Exception:  # a bug or the database, not the provider: the 200 is already sent, so report in-band
            log.exception("ask/stream failed after the response started")
            if not ended:
                ended = True
                yield sse("error", {"status": 500, "detail": "internal error"})
        finally:
            # Runs on normal end, on error, and when the client disconnects (Starlette cancels this generator).
            # Shielded: cleanup must finish even though the surrounding task is being cancelled.
            with anyio.CancelScope(shield=True):
                await upstream.aclose()  # closes the HTTP stream → the provider stops generating (and billing)
                if not ended:
                    async with db.tenant_session(tenant.tenant_id) as s3:
                        await abandon_answer(
                            s3,
                            tenant,
                            prep,
                            provider=llm.name,
                            model=llm.model,
                            partial_text="".join(raw),
                            llm_ms=(time.perf_counter() - t_llm) * 1000,
                            reasoning_chars=progress.chars if progress else 0,
                        )

    return StreamingResponse(events(), media_type="text/event-stream", headers=_SSE_HEADERS)
