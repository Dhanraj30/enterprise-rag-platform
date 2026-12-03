"""Answer a question with citations, or abstain.

    retrieve (hybrid + rerank) → weak-evidence gate → assemble context → LLM → parse JSON → validate citations
    → abstain if unsupported → log the query (latency, tokens, cost)

Two abstention paths, on purpose:
- *Before* the LLM: no hits, or the best reranker score is below `abstain_min_score`. Costs zero tokens and is
  deterministic — the common case for off-topic or unauthorised questions.
- *After* the LLM: the model says abstain, or it answered but cited nothing that survives validation. An answer
  with no valid citation is treated as unsupported and converted to an abstention (spec 6.5).

Citation validation is the security boundary: every [n] must map to a chunk that was in the authorised, included
evidence. Anything else is dropped and recorded in `dropped_citations`.
"""

import json
import logging
import re
import time
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app import cache
from app.auth import TenantContext
from app.config import get_settings
from app.embeddings import get_embedding_provider
from app.generation.context import ContextTrace, assemble, render_evidence
from app.generation.prompts import SYSTEM_PROMPT, build_user_prompt
from app.llm import LLMError, LLMProvider, estimate_cost_usd
from app.models import QueryLog
from app.rerank import get_reranker
from app.retrieval.service import Mode, search

log = logging.getLogger(__name__)


class BudgetExceeded(RuntimeError):
    """The tenant has spent its daily LLM token budget. Checked before the call (the gate is soft by one request)."""

    def __init__(self, used: int, limit: int) -> None:
        super().__init__(f"daily LLM token budget exhausted ({used}/{limit})")
        self.used, self.limit = used, limit


_JSON_BLOCK = re.compile(r"\{.*\}", re.S)
_CITE = re.compile(r"\[(\d+)\]")


@dataclass
class Citation:
    n: int
    chunk_id: UUID
    document_id: UUID
    document_title: str
    section_path: str | None
    page_number: int | None
    excerpt: str


@dataclass
class AnswerResult:
    question: str
    answer: str
    abstained: bool
    abstain_reason: str | None
    confidence: str
    citations: list[Citation]
    dropped_citations: list[int]
    context: ContextTrace
    provider: str | None
    model: str | None
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    retrieval_ms: float
    llm_ms: float
    total_ms: float
    hits_considered: int = 0
    best_score: float | None = None
    raw_model_output: str | None = None
    timings: dict[str, float] = field(default_factory=dict)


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


def validate_citations(raw: list, answer_text: str, trace: ContextTrace) -> tuple[list[Citation], list[int]]:
    """Keep only citations that point at included evidence. Also honours [n] markers inside the answer text."""
    valid_ns = {e.n: e for e in trace.included}
    wanted: list[int] = []
    for x in raw or []:
        try:
            wanted.append(int(x))
        except (TypeError, ValueError):
            continue
    wanted += [int(n) for n in _CITE.findall(answer_text or "")]
    kept: list[Citation] = []
    dropped: list[int] = []
    seen: set[int] = set()
    for n in wanted:
        if n in seen:
            continue
        seen.add(n)
        e = valid_ns.get(n)
        if e is None:
            dropped.append(n)
            continue
        kept.append(
            Citation(
                n=n,
                chunk_id=e.chunk_id,
                document_id=e.document_id,
                document_title=e.document_title,
                section_path=e.section_path,
                page_number=e.page_number,
                excerpt=e.text[:400],
            )
        )
    kept.sort(key=lambda c: c.n)
    return kept, dropped


async def answer_question(
    session: AsyncSession,
    tenant: TenantContext,
    question: str,
    *,
    llm: LLMProvider,
    mode: Mode = "hybrid",
    top_k: int = 8,
) -> AnswerResult:
    s = get_settings()
    t0 = time.perf_counter()

    # 1. retrieve
    res = await search(
        session,
        tenant,
        question,
        embedder=get_embedding_provider(),
        reranker=get_reranker(),
        mode=mode,
        top_k=max(top_k * 3, 12),  # over-fetch: per-document cap + dedupe still leave top_k pieces
        rerank=None,  # server default (RERANK_ENABLED, measured off)
    )
    retrieval_ms = res.latency_ms
    best = res.hits[0].score if res.hits else None

    def finish(result: AnswerResult) -> AnswerResult:
        result.total_ms = (time.perf_counter() - t0) * 1000
        return result

    # 2. weak-evidence gate (no LLM call)
    if not res.hits or (best is not None and best < s.abstain_min_score):
        reason = "no_evidence" if not res.hits else "weak_evidence"
        result = AnswerResult(
            question=question,
            answer="I could not find sufficient evidence in the documents available to you to answer this question.",
            abstained=True,
            abstain_reason=reason,
            confidence="low",
            citations=[],
            dropped_citations=[],
            context=ContextTrace(budget_tokens=s.max_context_tokens),
            provider=None,
            model=None,
            input_tokens=0,
            output_tokens=0,
            cost_usd=0.0,
            retrieval_ms=retrieval_ms,
            llm_ms=0.0,
            total_ms=0.0,
            hits_considered=len(res.hits),
            best_score=best,
            timings=res.timings_ms,
        )
        await log_query(session, tenant, finish(result), mode)
        return result

    # 3. context assembly
    trace = assemble(
        res.hits, max_tokens=s.max_context_tokens, max_items=top_k, max_per_document=s.max_chunks_per_document
    )
    user_prompt = build_user_prompt(question, render_evidence(trace))

    # 4. LLM
    if s.tenant_daily_token_budget > 0:
        used = await cache.tokens_used_today(tenant.tenant_id)
        if used >= s.tenant_daily_token_budget:
            raise BudgetExceeded(used, s.tenant_daily_token_budget)
    llm_result = await llm.complete(SYSTEM_PROMPT, user_prompt, max_tokens=s.max_answer_tokens)  # may raise LLMError
    await cache.add_tokens(tenant.tenant_id, llm_result.input_tokens + llm_result.output_tokens)

    # 5. parse + validate
    parsed = parse_model_json(llm_result.text)
    if parsed is None:
        answer_text, raw_cites, abstain, confidence = "", [], True, "low"
        # distinguish "hit the token cap" (a budget problem we can fix) from "model ignored the format"
        abstain_reason: str | None = "truncated_model_output" if llm_result.truncated else "unparseable_model_output"
    else:
        answer_text = str(parsed.get("answer") or "")
        raw_cites = parsed.get("citations") or []
        abstain = bool(parsed.get("abstain", False))
        confidence = str(parsed.get("confidence") or "medium")
        abstain_reason = "model_abstained" if abstain else None

    citations, dropped = validate_citations(raw_cites, answer_text, trace)
    if not abstain and not citations:
        abstain, abstain_reason, confidence = True, "unsupported_answer", "low"
        answer_text = "I could not produce an answer supported by the available evidence."
    if abstain:
        citations = []  # an abstention carries no citations

    result = AnswerResult(
        question=question,
        answer=answer_text,
        abstained=abstain,
        abstain_reason=abstain_reason,
        confidence=confidence,
        citations=citations,
        dropped_citations=dropped,
        context=trace,
        provider=llm_result.provider,
        model=llm_result.model,
        input_tokens=llm_result.input_tokens,
        output_tokens=llm_result.output_tokens,
        cost_usd=estimate_cost_usd(s, llm_result.provider, llm_result.input_tokens, llm_result.output_tokens),
        retrieval_ms=retrieval_ms,
        llm_ms=llm_result.latency_ms,
        total_ms=0.0,
        hits_considered=len(res.hits),
        best_score=best,
        raw_model_output=llm_result.text,
        timings=res.timings_ms,
    )
    await log_query(session, tenant, finish(result), mode)
    return result


async def log_query(session: AsyncSession, tenant: TenantContext, r: AnswerResult, mode: str) -> None:
    session.add(
        QueryLog(
            tenant_id=tenant.tenant_id,
            api_key_id=tenant.api_key_id,
            question=r.question[:2000],
            mode=mode,
            abstained=r.abstained,
            abstain_reason=r.abstain_reason,
            citation_count=len(r.citations),
            dropped_citation_count=len(r.dropped_citations),
            hits_considered=r.hits_considered,
            best_score=r.best_score,
            llm_provider=r.provider,
            llm_model=r.model,
            input_tokens=r.input_tokens,
            output_tokens=r.output_tokens,
            cost_usd=r.cost_usd,
            retrieval_ms=r.retrieval_ms,
            llm_ms=r.llm_ms,
            total_ms=r.total_ms,
        )
    )
    await _commit_log(session)


async def log_cache_hit(
    session: AsyncSession, tenant: TenantContext, question: str, mode: str, payload: dict, total_ms: float
) -> None:
    """A cache hit is still a question asked: log it (0 tokens, 0 cost) so hit rate and p50 are visible in SQL."""
    session.add(
        QueryLog(
            tenant_id=tenant.tenant_id,
            api_key_id=tenant.api_key_id,
            question=question[:2000],
            mode=mode,
            abstained=payload["abstained"],
            abstain_reason=payload.get("abstain_reason"),
            citation_count=len(payload.get("citations") or []),
            dropped_citation_count=len(payload.get("dropped_citations") or []),
            llm_provider=payload.get("provider"),
            llm_model=payload.get("model"),
            input_tokens=0,
            output_tokens=0,
            cost_usd=0.0,
            retrieval_ms=0.0,
            llm_ms=0.0,
            total_ms=total_ms,
            cache_hit=True,
        )
    )
    await _commit_log(session)


async def _commit_log(session: AsyncSession) -> None:
    try:
        await session.commit()
    except Exception:  # logging must never break answering
        log.exception("failed to write query log")
        await session.rollback()


__all__ = ["AnswerResult", "Citation", "LLMError", "answer_question", "parse_model_json", "validate_citations"]
