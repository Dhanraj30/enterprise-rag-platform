"""Answer a question with citations, or abstain.

    retrieve (hybrid) → weak-evidence gate → multi-part handling (rerank / planner sub-queries, planner.py)
    → corroborate (second pass on the answer sentence) → assemble context → LLM → parse JSON
    → validate citations + conflicts → abstain if unsupported → log the query

Two abstention paths, on purpose:
- *Before* the LLM: no hits, or the best reranker score is below `abstain_min_score`. Costs zero tokens and is
  deterministic — the common case for off-topic or unauthorised questions.
- *After* the LLM: the model says abstain, or it answered but cited nothing that survives validation. An answer
  with no valid citation is treated as unsupported and converted to an abstention (spec 6.5).

Citation validation is the security boundary: every [n] must map to a chunk that was in the authorised, included
evidence. Anything else is dropped and recorded in `dropped_citations`.

Conflicts (note 08) get the same treatment: the model reports them as structured data, and the server keeps a
conflict only if it can be checked — at least two claims, each citing included evidence, from at least two
different documents, with values that actually differ. Anything else is dropped (`dropped_conflicts`), which is
what stops "both documents say 24 days" from being shown as a disagreement.
"""

import logging
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app import cache, tracing
from app.auth import TenantContext
from app.config import Settings, get_settings
from app.embeddings import get_embedding_provider
from app.generation.context import ContextTrace, assemble, render_evidence
from app.generation.guard import contacts_in, leaks_instructions, new_boundary, sanitize_links, scan_injection
from app.generation.planner import QueryPlan, merge_interleaved, multi_part_signals, plan_queries
from app.generation.prompts import SYSTEM_PROMPT, build_user_prompt
from app.llm import LLMError, LLMProvider, LLMResult, estimate_cost_usd, parse_model_json, traced_complete
from app.models import QueryLog
from app.rerank import get_reranker
from app.retrieval.corroborate import Corroboration, corroborate
from app.retrieval.service import CANDIDATE_POOL, Mode, rerank_candidates, search

log = logging.getLogger(__name__)


class BudgetExceeded(RuntimeError):
    """The tenant has spent its daily LLM token budget. Checked before the call (the gate is soft by one request)."""

    def __init__(self, used: int, limit: int) -> None:
        super().__init__(f"daily LLM token budget exhausted ({used}/{limit})")
        self.used, self.limit = used, limit


_CITE = re.compile(r"\[(\d+)\]")
_NUM = re.compile(r"\d+")
_ALNUM = re.compile(r"[a-z]+")
_FILLER = {"the", "a", "an", "is", "are", "at", "on", "in", "of", "per", "each", "every", "and", "to", "for"}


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
class ConflictClaim:
    value: str
    n: int
    document_id: UUID
    document_title: str
    content_date: date | None


@dataclass
class Conflict:
    topic: str
    claims: list[ConflictClaim]
    resolved_by: int | None  # evidence number of the source that explicitly replaces the others, or None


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
    corroboration: Corroboration | None = None
    plan: QueryPlan = field(default_factory=QueryPlan)  # multi-part handling (M6, note 14)
    raw_model_output: str | None = None
    timings: dict[str, float] = field(default_factory=dict)
    conflicts: list[Conflict] = field(default_factory=list)
    dropped_conflicts: int = 0
    flagged_evidence: list[int] = field(default_factory=list)  # evidence numbers with instruction-like text (note 10)
    removed_links: int = 0  # images / URLs not in the evidence, removed from the answer


NO_EVIDENCE_ANSWER = "I could not find sufficient evidence in the documents available to you to answer this question."
RETRY_ANSWER = "I could not produce a reliable answer this time. Please try again."  # truncated / unparseable output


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


def value_key(value: str) -> tuple:
    """What a claimed value *means*, for comparing two claims: its numbers in order when it has any
    ('Monday 09:30 IST' → (9, 30); '₹8,000 per week' → (8000,)), otherwise its content words.
    So '24 days' and '24 days per year' are the same value, and '10:00' vs '09:30' are different."""
    nums = tuple(int(n) for n in _NUM.findall(value.replace(",", "")))
    if nums:
        return ("n", *nums)
    return ("w", *sorted(set(_ALNUM.findall(value.lower())) - _FILLER))


def allowed_contacts(trace: ContextTrace) -> set[str]:
    """URLs / emails an answer may contain: those quoted in evidence that was NOT flagged as instruction-like."""
    return contacts_in([e.text for e in trace.included if not e.flags])


def validate_conflicts(raw: object, trace: ContextTrace) -> tuple[list[Conflict], int]:
    """Keep only conflicts the server can check. Returns (kept, number dropped)."""
    if not isinstance(raw, list):
        return [], 0
    by_n = {e.n: e for e in trace.included}
    kept: list[Conflict] = []
    dropped = 0
    for item in raw:
        if not isinstance(item, dict):
            dropped += 1
            continue
        claims: list[ConflictClaim] = []
        seen: set[int] = set()
        for c in item.get("claims") or []:
            if not isinstance(c, dict):
                continue
            try:
                n = int(c.get("cite"))
            except (TypeError, ValueError):
                continue
            e = by_n.get(n)
            value = str(c.get("value") or "").strip()
            if e is None or not value or n in seen:
                continue  # cites evidence the model never saw, or says nothing
            if e.flags:
                continue  # a passage that tries to instruct the model cannot be a side of "sources disagree" (note 10)
            seen.add(n)
            claims.append(ConflictClaim(value[:300], n, e.document_id, e.document_title, e.content_date))
        differs = len({value_key(c.value) for c in claims}) >= 2
        two_docs = len({c.document_id for c in claims}) >= 2
        if len(claims) < 2 or not differs or not two_docs:
            dropped += 1
            continue
        try:
            rb = int(item["resolved_by"]) if item.get("resolved_by") is not None else None
        except (TypeError, ValueError):
            rb = None
        kept.append(
            Conflict(
                topic=str(item.get("topic") or "")[:200],
                claims=claims,
                resolved_by=rb if rb in by_n and not by_n[rb].flags else None,
            )
        )
    return kept, dropped


@dataclass
class PreparedAnswer:
    """Everything up to the LLM call: retrieval, corroboration, context, prompt. Shared by /ask and /ask/stream."""

    question: str
    mode: str
    trace: ContextTrace
    user_prompt: str
    retrieval_ms: float
    hits_considered: int
    best_score: float | None
    timings: dict[str, float]
    corroboration: Corroboration | None
    t0: float  # perf_counter at the start, for total_ms
    plan: QueryPlan = field(default_factory=QueryPlan)  # multi-part handling (M6); tokens count toward usage


async def prepare_answer(
    session: AsyncSession,
    tenant: TenantContext,
    question: str,
    *,
    mode: Mode = "hybrid",
    top_k: int = 8,
    llm: LLMProvider | None = None,
) -> PreparedAnswer | AnswerResult:
    """Retrieve and build the prompt. Returns a finished AnswerResult (already logged) when the weak-evidence gate
    abstains without calling the LLM; otherwise a PreparedAnswer ready for complete() or stream().
    `llm` is only used by the query planner (QUERY_PLANNER); without it no question is planned."""
    s = get_settings()
    t0 = time.perf_counter()
    fetch = max(top_k * 3, 12)  # over-fetch: per-document cap + dedupe still leave top_k pieces
    plan = QueryPlan(signals=multi_part_signals(question))
    # Multi-part questions get a cross-encoder pass (note 14) unless every search is reranked anyway. It runs after
    # the gate below, so fetch the whole candidate pool unreranked first: the gate's threshold is for fused scores.
    focus = bool(plan.signals) and s.multi_part_rerank and not s.rerank_enabled

    # 1. retrieve
    res = await search(
        session,
        tenant,
        question,
        embedder=get_embedding_provider(),
        reranker=get_reranker(),
        mode=mode,
        top_k=max(fetch, CANDIDATE_POOL) if focus else fetch,
        rerank=False if focus else None,  # None = server default (RERANK_ENABLED, measured off)
    )
    retrieval_ms = res.latency_ms
    best = res.hits[0].score if res.hits else None

    # 2. weak-evidence gate (no LLM call)
    if not res.hits or (best is not None and best < s.abstain_min_score):
        reason = "no_evidence" if not res.hits else "weak_evidence"
        tracing.event("rag.gate_abstained", reason=reason, best_score=best)
        result = AnswerResult(
            question=question,
            answer=NO_EVIDENCE_ANSWER,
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
            total_ms=(time.perf_counter() - t0) * 1000,
            hits_considered=len(res.hits),
            best_score=best,
            timings=res.timings_ms,
        )
        await log_query(session, tenant, result, mode)
        return result

    # 2b. multi-part questions: rerank (no LLM), and/or plan sub-queries (LLM) and interleave their results
    hits = res.hits
    if focus:
        hits = (await rerank_candidates(get_reranker(), question, hits, res.timings_ms))[:fetch]
        retrieval_ms += res.timings_ms["rerank"]
    if llm is not None and s.query_planner != "off" and (plan.signals or s.query_planner == "always"):
        await check_budget(tenant)  # the planner spends tokens too
        plan = await plan_queries(llm, question, mode=s.query_planner, max_queries=s.planner_max_queries)
        await cache.add_tokens(tenant.tenant_id, plan.input_tokens + plan.output_tokens)  # counted even if answer fails
        res.timings_ms["plan"] = plan.ms
        retrieval_ms += plan.ms
        if plan.queries:
            with tracing.span("rag.subqueries", res.timings_ms, queries=len(plan.queries)):
                sub_lists = [
                    (
                        await search(
                            session,
                            tenant,
                            q,  # same tenant session: RLS + ACL filters apply to every sub-query
                            embedder=get_embedding_provider(),
                            reranker=get_reranker(),
                            mode=mode,
                            top_k=fetch,
                            rerank=True if focus else None,
                        )
                    ).hits
                    for q in plan.queries
                ]
            hits = merge_interleaved(hits, sub_lists)
            retrieval_ms += res.timings_ms["subqueries"]
    plan.reranked = focus

    # 3. corroboration: a second pass for other sources that state the same fact (so disagreements are visible)
    corr: Corroboration | None = None
    if s.corroboration_enabled:
        with tracing.span("rag.corroborate") as sp:
            corr = await corroborate(
                session,
                tenant,
                question,
                hits,
                embedder=get_embedding_provider(),
                reranker=get_reranker(),
                first_pass_top=top_k,
            )
            sp.set_attribute("added", len(corr.added))
        res.timings_ms["corroboration"] = corr.ms
        retrieval_ms += corr.ms

    # 4. context assembly + prompt
    with tracing.span("rag.assemble", budget_tokens=s.max_context_tokens) as sp:
        trace = assemble(
            hits,
            max_tokens=s.max_context_tokens,
            max_items=top_k,
            max_per_document=s.max_chunks_per_document,
            corroborating=corr.added if corr else None,
        )
        sp.set_attributes(
            {"included": len(trace.included), "excluded": len(trace.excluded), "used_tokens": trace.used_tokens}
        )
    with tracing.span("rag.guard_scan", passages=len(trace.included)) as sp:
        for e in trace.included:  # prompt-injection detection: mark it in the prompt, report it, count it (note 10)
            e.flags = scan_injection(e.text)
        sp.set_attribute("flagged", sum(1 for e in trace.included if e.flags))
    today = datetime.now(UTC).date().isoformat()
    return PreparedAnswer(
        question=question,
        mode=mode,
        trace=trace,
        user_prompt=build_user_prompt(question, render_evidence(trace), today, new_boundary()),
        retrieval_ms=retrieval_ms,
        hits_considered=len(hits),
        best_score=best,
        timings=res.timings_ms,
        corroboration=corr,
        t0=t0,
        plan=plan,
    )


async def check_budget(tenant: TenantContext) -> None:
    """Raise BudgetExceeded before spending tokens. Soft by one request: concurrent requests can each pass."""
    s = get_settings()
    if s.tenant_daily_token_budget > 0:
        used = await cache.tokens_used_today(tenant.tenant_id)
        if used >= s.tenant_daily_token_budget:
            raise BudgetExceeded(used, s.tenant_daily_token_budget)


async def finish_answer(
    session: AsyncSession, tenant: TenantContext, prep: PreparedAnswer, llm_result: LLMResult
) -> AnswerResult:
    """Parse the model output, validate citations and conflicts, apply the abstention rules, count tokens, log."""
    s = get_settings()
    await cache.add_tokens(tenant.tenant_id, llm_result.input_tokens + llm_result.output_tokens)
    with tracing.span("rag.validate") as sp:
        result = _validate(s, prep, llm_result)
        sp.set_attributes(
            {
                "abstained": result.abstained,
                "abstain_reason": result.abstain_reason or "",
                "citations": len(result.citations),
                "dropped_citations": len(result.dropped_citations),
                "conflicts": len(result.conflicts),
                "dropped_conflicts": result.dropped_conflicts,
                "removed_links": result.removed_links,
                "flagged_evidence": len(result.flagged_evidence),
            }
        )
    await log_query(session, tenant, result, prep.mode)
    return result


def _validate(s: Settings, prep: PreparedAnswer, llm_result: LLMResult) -> AnswerResult:
    trace = prep.trace
    parsed = parse_model_json(llm_result.text)
    raw_conflicts: object = []
    if parsed is None:
        answer_text, raw_cites, abstain, confidence = "", [], True, "low"
        # distinguish "hit the token cap" (a budget problem we can fix) from "model ignored the format"
        abstain_reason: str | None = "truncated_model_output" if llm_result.truncated else "unparseable_model_output"
    else:
        answer_text = str(parsed.get("answer") or "")
        raw_cites = parsed.get("citations") or []
        if not isinstance(raw_cites, list):
            raw_cites = []
        abstain = bool(parsed.get("abstain", False))
        confidence = str(parsed.get("confidence") or "medium")
        abstain_reason = "model_abstained" if abstain else None
        raw_conflicts = parsed.get("conflicts") or []

    conflicts, dropped_conflicts = validate_conflicts(raw_conflicts, trace)
    # sources behind a reported conflict are sources of the answer: the reader must be able to open both
    conflict_cites = [c.n for k in conflicts for c in k.claims] + [k.resolved_by for k in conflicts if k.resolved_by]
    citations, dropped = validate_citations(list(raw_cites) + conflict_cites, answer_text, trace)
    # What the user may see of the model's text: no citation that leads nowhere, no image, no URL or email that a
    # clean passage does not contain. The streaming path applies the same rules piece by piece (streaming.py).
    answer_text = strip_invalid_markers(answer_text, {e.n for e in trace.included})
    allowed = allowed_contacts(trace)
    answer_text, removed_links = sanitize_links(answer_text, allowed)
    for k in conflicts:  # conflict claims are shown to the user too
        k.topic, n = sanitize_links(k.topic, allowed)
        removed_links += n
        for c in k.claims:
            c.value, n = sanitize_links(c.value, allowed)
            removed_links += n
    if leaks_instructions(llm_result.text):  # the model was steered into dumping its rules: distrust the whole answer
        abstain, abstain_reason, confidence = True, "policy_violation", "low"
        answer_text = "I can't answer this: the response did not pass a safety check."
    if not abstain and not citations:
        abstain, abstain_reason, confidence = True, "unsupported_answer", "low"
        answer_text = "I could not produce an answer supported by the available evidence."
    if abstain:
        citations, conflicts = [], []  # an abstention carries no citations and no conflicts
        if not answer_text.strip():  # never show a blank answer (Gemini abstains with "answer": "": 17 of 41 times)
            answer_text = NO_EVIDENCE_ANSWER if abstain_reason == "model_abstained" else RETRY_ANSWER

    # usage of the whole question: the answer call plus the planner's call (same provider), if it ran
    input_tokens = llm_result.input_tokens + prep.plan.input_tokens
    output_tokens = llm_result.output_tokens + prep.plan.output_tokens
    return AnswerResult(
        question=prep.question,
        answer=answer_text,
        abstained=abstain,
        abstain_reason=abstain_reason,
        confidence=confidence,
        citations=citations,
        dropped_citations=dropped,
        context=trace,
        provider=llm_result.provider,
        model=llm_result.model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=estimate_cost_usd(s, llm_result.provider, input_tokens, output_tokens),
        retrieval_ms=prep.retrieval_ms,
        llm_ms=llm_result.latency_ms,
        total_ms=(time.perf_counter() - prep.t0) * 1000,
        hits_considered=prep.hits_considered,
        best_score=prep.best_score,
        raw_model_output=llm_result.text,
        timings=prep.timings,
        corroboration=prep.corroboration,
        plan=prep.plan,
        conflicts=conflicts,
        dropped_conflicts=dropped_conflicts,
        flagged_evidence=[e.n for e in trace.included if e.flags],
        removed_links=removed_links,
    )


async def abandon_answer(
    session: AsyncSession,
    tenant: TenantContext,
    prep: PreparedAnswer,
    *,
    provider: str,
    model: str,
    partial_text: str,
    llm_ms: float,
    reasoning_chars: int = 0,
) -> None:
    """The client went away mid-stream (note 09). The provider already generated — and bills — part of the answer,
    so the tokens still count against the tenant's budget and the question is still logged. Usage only arrives in
    the stream's last chunk, so the counts here are estimates (≈ 4 characters per token). Hidden reasoning is billed
    as output too, so its characters count."""
    s = get_settings()
    input_tokens = (len(SYSTEM_PROMPT) + len(prep.user_prompt)) // 4
    output_tokens = (len(partial_text) + reasoning_chars) // 4
    await cache.add_tokens(tenant.tenant_id, input_tokens + output_tokens)
    input_tokens += prep.plan.input_tokens  # the planner's own tokens were added to the budget when it ran
    output_tokens += prep.plan.output_tokens
    result = AnswerResult(
        question=prep.question,
        answer="",
        abstained=True,  # nothing validated reached the user
        abstain_reason="client_disconnected",
        confidence="low",
        citations=[],
        dropped_citations=[],
        context=prep.trace,
        provider=provider,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=estimate_cost_usd(s, provider, input_tokens, output_tokens),
        retrieval_ms=prep.retrieval_ms,
        llm_ms=llm_ms,
        total_ms=(time.perf_counter() - prep.t0) * 1000,
        hits_considered=prep.hits_considered,
        best_score=prep.best_score,
        timings=prep.timings,
        corroboration=prep.corroboration,
        plan=prep.plan,
    )
    await log_query(session, tenant, result, prep.mode)


def strip_invalid_markers(text: str, valid: set[int]) -> str:
    """Remove [n] markers that point at no evidence, so the reader never sees a citation that leads nowhere.
    They are still reported in `dropped_citations`. The streaming path applies the same rule token by token."""
    return re.sub(r"\s*\[(\d+)\]", lambda m: m.group(0) if int(m.group(1)) in valid else "", text)


async def answer_question(
    session: AsyncSession,
    tenant: TenantContext,
    question: str,
    *,
    llm: LLMProvider,
    mode: Mode = "hybrid",
    top_k: int = 8,
) -> AnswerResult:
    """retrieve → gate → corroborate → assemble → LLM → validate → log (non-streaming)."""
    prep = await prepare_answer(session, tenant, question, mode=mode, top_k=top_k, llm=llm)
    if isinstance(prep, AnswerResult):
        return prep  # gate abstention, already logged
    await check_budget(tenant)
    llm_result = await traced_complete(
        llm, SYSTEM_PROMPT, prep.user_prompt, max_tokens=get_settings().max_answer_tokens
    )
    return await finish_answer(session, tenant, prep, llm_result)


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
            conflict_count=len(r.conflicts),
            flagged_evidence_count=len(r.flagged_evidence),
            removed_link_count=r.removed_links,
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
            conflict_count=len(payload.get("conflicts") or []),
            flagged_evidence_count=len(payload.get("flagged_evidence") or []),
            removed_link_count=payload.get("removed_links") or 0,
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


__all__ = [
    "AnswerResult",
    "PreparedAnswer",
    "abandon_answer",
    "check_budget",
    "finish_answer",
    "prepare_answer",
    "strip_invalid_markers",
    "Citation",
    "Conflict",
    "ConflictClaim",
    "LLMError",
    "answer_question",
    "parse_model_json",
    "validate_citations",
    "validate_conflicts",
    "value_key",
]
