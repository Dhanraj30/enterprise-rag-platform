"""POST /ask: grounded answer with citations, or an abstention."""

from fastapi import APIRouter, HTTPException, status

from app.deps import DbSession
from app.generation.service import answer_question
from app.llm import LLMError, LLMNotConfigured, LLMRateLimited, get_llm_provider
from app.ratelimit import AskLimitedTenant
from app.schemas import AskRequest, AskResponse, CitationOut, ContextTraceOut, ExcludedOut

router = APIRouter(tags=["ask"])


@router.post("/ask", response_model=AskResponse)
async def ask(tenant: AskLimitedTenant, session: DbSession, body: AskRequest) -> AskResponse:
    try:
        llm = get_llm_provider()
    except LLMNotConfigured as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e)) from e
    try:
        r = await answer_question(session, tenant, body.question, llm=llm, mode=body.mode, top_k=body.top_k)  # type: ignore[arg-type]
    except LLMRateLimited as e:
        # Upstream quota, not an upstream fault: tell the client when to retry instead of reporting a broken gateway.
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "LLM provider is rate limiting us; retry shortly",
            headers={"Retry-After": str(max(1, int(e.retry_after + 0.999)))},
        ) from e
    except LLMError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"LLM provider failed: {e}") from e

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
        context=ContextTraceOut(
            included=[e.n for e in r.context.included],
            included_titles=[
                f"[{e.n}] {e.document_title}" + (f" › {e.section_path}" if e.section_path else "")
                for e in r.context.included
            ],
            excluded=[ExcludedOut(document_title=x.document_title, reason=x.reason) for x in r.context.excluded],
            budget_tokens=r.context.budget_tokens,
            used_tokens=r.context.used_tokens,
        )
        if body.include_trace
        else None,
        provider=r.provider,
        model=r.model,
        usage={"input_tokens": r.input_tokens, "output_tokens": r.output_tokens, "cost_usd": r.cost_usd},
        latency_ms={"retrieval": round(r.retrieval_ms, 1), "llm": round(r.llm_ms, 1), "total": round(r.total_ms, 1)},
    )
