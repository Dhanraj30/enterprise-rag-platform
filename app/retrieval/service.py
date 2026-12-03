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

    dense: list[Candidate] = []
    keyword: list[Candidate] = []
    if mode in ("dense", "hybrid"):
        t = time.perf_counter()
        qvec = await asyncio.to_thread(embedder.embed_query, query)
        timings["embed_query"] = (time.perf_counter() - t) * 1000
        t = time.perf_counter()
        dense = await dense_search(session, tenant, qvec, pool)
        timings["dense"] = (time.perf_counter() - t) * 1000
    if mode in ("keyword", "hybrid"):
        t = time.perf_counter()
        keyword = await keyword_search(session, tenant, query, pool)
        timings["keyword"] = (time.perf_counter() - t) * 1000

    # Identifier-shaped tokens (INC-2026-003, FLEET-4821, fleet.telemetry.v2) get a literal-match retriever as well;
    # neither embeddings nor the stemmed text index can find these reliably.
    exact: list[Candidate] = []
    identifiers = extract_identifiers(query)
    if identifiers and mode in ("keyword", "hybrid"):
        t = time.perf_counter()
        exact = await exact_search(session, tenant, identifiers, pool)
        timings["exact"] = (time.perf_counter() - t) * 1000

    if mode == "hybrid":
        candidates = rrf_fuse(dense, keyword, exact) if exact else rrf_fuse(dense, keyword)
    elif mode == "keyword":
        candidates = rrf_fuse(keyword, exact) if exact else keyword
    else:
        candidates = dense

    if rerank and candidates:
        t = time.perf_counter()
        candidates = candidates[:pool]  # hybrid can fuse up to 2×pool unique chunks; rerank cost is linear in count
        scores = await asyncio.to_thread(reranker.score, query, [c.text for c in candidates])
        for cand, s in zip(candidates, scores, strict=True):
            cand.score = s
        candidates.sort(key=lambda c: c.score, reverse=True)
        timings["rerank"] = (time.perf_counter() - t) * 1000

    return SearchResult(
        hits=candidates[:top_k],
        mode=mode,
        reranked=bool(rerank and candidates),
        latency_ms=(time.perf_counter() - t0) * 1000,
        timings_ms=timings,
    )
