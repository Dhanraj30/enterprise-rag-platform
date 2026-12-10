"""The retrieval pipeline (spec 6.3): retrieve candidates → fuse → rerank → top-k.

    dense    : embed query → HNSW nearest neighbours
    keyword  : full-text match + ts_rank_cd
    hybrid   : both, merged with RRF
    + rerank : cross-encoder re-scores the top CANDIDATE_POOL and we keep top_k

Over-fetch is deliberate: fusion and reranking can only promote chunks that were retrieved in the first place,
so each retriever returns more than top_k (CANDIDATE_POOL) and the final cut happens last.
"""

import asyncio
import time
from dataclasses import dataclass
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app import tracing
from app.auth import TenantContext
from app.config import get_settings
from app.embeddings import EmbeddingProvider
from app.rerank import Reranker
from app.retrieval.base import Candidate
from app.retrieval.dense import dense_search
from app.retrieval.exact import exact_search, extract_identifiers
from app.retrieval.fusion import rrf_fuse
from app.retrieval.keyword import keyword_search

Mode = Literal["dense", "keyword", "hybrid"]
CANDIDATE_POOL = 30


@dataclass
class SearchResult:
    hits: list[Candidate]
    mode: Mode
    reranked: bool
    latency_ms: float
    timings_ms: dict[str, float]


async def search(
    session: AsyncSession,
    tenant: TenantContext,
    query: str,
    *,
    embedder: EmbeddingProvider,
    reranker: Reranker,
    mode: Mode = "hybrid",
    top_k: int = 5,
    rerank: bool | None = None,
) -> SearchResult:
    if rerank is None:
        rerank = get_settings().rerank_enabled  # measured: off by default (note 05)
    t0 = time.perf_counter()
    timings: dict[str, float] = {}
    pool = max(CANDIDATE_POOL, top_k)
    identifiers = extract_identifiers(query)

    # One span per stage. `tracing.span(..., timings)` also writes the stage's ms into `timings`, so the
    # `timings_ms` the API returns and the trace are the same measurement. Attributes: counts and lengths only.
    with tracing.span(
        "retrieve", mode=mode, top_k=top_k, rerank=bool(rerank), query_chars=len(query), identifiers=len(identifiers)
    ) as root:
        dense: list[Candidate] = []
        keyword: list[Candidate] = []
        if mode in ("dense", "hybrid"):
            with tracing.span("retrieve.embed_query", timings, model=type(embedder).__name__):
                qvec = await asyncio.to_thread(embedder.embed_query, query)
            with tracing.span("retrieve.dense", timings, pool=pool) as sp:
                dense = await dense_search(session, tenant, qvec, pool)
                sp.set_attribute("results", len(dense))
        if mode in ("keyword", "hybrid"):
            with tracing.span("retrieve.keyword", timings, pool=pool) as sp:
                keyword = await keyword_search(session, tenant, query, pool)
                sp.set_attribute("results", len(keyword))

        # Identifier-shaped tokens (INC-2026-003, FLEET-4821, fleet.telemetry.v2) get a literal-match retriever as
        # well; neither embeddings nor the stemmed text index can find these reliably.
        exact: list[Candidate] = []
        if identifiers and mode in ("keyword", "hybrid"):
            with tracing.span("retrieve.exact", timings, identifiers=len(identifiers)) as sp:
                exact = await exact_search(session, tenant, identifiers, pool)
                sp.set_attribute("results", len(exact))

        if mode == "hybrid":
            candidates = rrf_fuse(dense, keyword, exact) if exact else rrf_fuse(dense, keyword)
        elif mode == "keyword":
            candidates = rrf_fuse(keyword, exact) if exact else keyword
        else:
            candidates = dense

        if rerank and candidates:
            # hybrid can fuse up to 2×pool unique chunks; the cross-encoder's cost is linear in count
            candidates = await rerank_candidates(reranker, query, candidates[:pool], timings)
        root.set_attributes(
            {
                "candidates": len(candidates),
                "hits": min(top_k, len(candidates)),
                "documents": _distinct_docs(candidates[:top_k]),
            }
        )

    return SearchResult(
        hits=candidates[:top_k],
        mode=mode,
        reranked=bool(rerank and candidates),
        latency_ms=(time.perf_counter() - t0) * 1000,
        timings_ms=timings,
    )


async def rerank_candidates(
    reranker: Reranker, query: str, candidates: list[Candidate], timings: dict[str, float]
) -> list[Candidate]:
    """Cross-encoder re-scoring: each candidate's score becomes the model's logit for (query, text), best first.
    Callers cut the list first (cost is linear in its length). Also used on its own for multi-part questions
    (generation/service.py), AFTER the weak-evidence gate has seen the fused scores: logits can be negative and
    would trip a gate calibrated for RRF scores."""
    with tracing.span("retrieve.rerank", timings) as sp:
        sp.set_attribute("candidates", len(candidates))
        scores = await asyncio.to_thread(reranker.score, query, [c.text for c in candidates])
        for cand, score in zip(candidates, scores, strict=True):
            cand.score = score
        return sorted(candidates, key=lambda c: c.score, reverse=True)


def _distinct_docs(hits: list[Candidate]) -> int:
    return len({h.document_id for h in hits})
