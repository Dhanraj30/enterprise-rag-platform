"""POST /ask: grounded answer with citations, or an abstention.

Flow: rate limit → answer cache (Redis) → [miss] budget check → pipeline → cache the result → respond.
"""

import time

from fastapi import APIRouter, HTTPException, status

from app import cache
from app.config import get_settings
from app.deps import DbSession
from app.generation.service import BudgetExceeded, answer_question, log_cache_hit
from app.llm import LLMError, LLMNotConfigured, LLMRateLimited, get_llm_provider
from app.ratelimit import AskLimitedTenant
from app.schemas import (
    AskRequest,
    AskResponse,
    CitationOut,
    ConflictClaimOut,
    ConflictOut,
    ContextTraceOut,
    ExcludedOut,
)

router = APIRouter(tags=["ask"])

# Do not cache results that came from a transient failure; the next attempt may succeed.
_UNCACHEABLE_REASONS = {"truncated_model_output", "unparseable_model_output"}


@router.post("/ask", response_model=AskResponse)
async def ask(tenant: AskLimitedTenant, session: DbSession, body: AskRequest) -> AskResponse:
    t0 = time.perf_counter()
    s = get_settings()
    try:
        llm = get_llm_provider()
    except LLMNotConfigured as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e)) from e

    # 1. cache lookup — key = tenant + ACL scope + corpus version + normalised question + mode + top_k + model
    cv = await cache.corpus_version(tenant.tenant_id)
    key = cache.answer_key(tenant, cv, question=body.question, mode=body.mode, top_k=body.top_k, model=llm.model)
    hit = await cache.get_answer(key)
    if hit is not None:
        total_ms = (time.perf_counter() - t0) * 1000
        await log_cache_hit(session, tenant, body.question, body.mode, hit, total_ms)
        hit["cached"] = True
        hit["usage"] = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
        hit["latency_ms"] = {"retrieval": 0.0, "llm": 0.0, "total": round(total_ms, 1)}
        if not body.include_trace:
            hit["context"] = None
        return AskResponse(**hit)

    # 2. miss → full pipeline
    try:
        r = await answer_question(session, tenant, body.question, llm=llm, mode=body.mode, top_k=body.top_k)  # type: ignore[arg-type]
    except BudgetExceeded as e:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"{e}; resets at 00:00 UTC",
            headers={"Retry-After": str(cache.seconds_until_utc_midnight())},
        ) from e
    except LLMRateLimited as e:
        # Upstream quota, not an upstream fault: tell the client when to retry instead of reporting a broken gateway.
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "LLM provider is rate limiting us; retry shortly",
            headers={"Retry-After": str(max(1, int(e.retry_after + 0.999)))},
        ) from e
    except LLMError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"LLM provider failed: {e}") from e

    response = AskResponse(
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
        ),
        provider=r.provider,
        model=r.model,
        usage={"input_tokens": r.input_tokens, "output_tokens": r.output_tokens, "cost_usd": r.cost_usd},
        latency_ms={"retrieval": round(r.retrieval_ms, 1), "llm": round(r.llm_ms, 1), "total": round(r.total_ms, 1)},
        cached=False,
    )

    # 3. store (always with the trace, so a later caller asking for it gets it). Only when an LLM actually answered
    #    or deliberately abstained; zero-token gate abstentions are cheap to recompute and not worth a slot.
    if r.provider is not None and r.abstain_reason not in _UNCACHEABLE_REASONS:
        await cache.set_answer(key, response.model_dump(mode="json"), s.answer_cache_ttl_seconds)

    if not body.include_trace:
        response.context = None
    return response
