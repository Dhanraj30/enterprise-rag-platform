"""Sparse (keyword) retrieval with Postgres full-text search.

Query construction matters more than it looks:
- `websearch_to_tsquery` / `plainto_tsquery` AND every term. For a natural-language *question* ("how many days
  of annual leave do employees get per year?") that demands every stemmed word appear in one chunk, and recall
  collapses (measured: recall@5 0.33 on our dev set).
- BM25-style engines OR the terms and let ranking sort it out. We do the same: split the query into words and
  build `to_tsquery('english', 'w1 | w2 | …')`. Stemming and stop-word removal still come from the 'english'
  config ("robots" → "robot"; "the", "how" dropped).
- `@@` is the match operator and uses the GIN index on `tsv`. `ts_rank_cd` scores by term frequency and
  proximity ("cover density"). It is BM25-like but not BM25 (no corpus-wide length normalisation); good enough
  as the sparse half of hybrid search.
"""

import re

from sqlalchemy import Select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import TenantContext
from app.models import Chunk
from app.retrieval.base import Candidate, row_to_candidate, searchable_chunks

_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9.\-]*")


def or_query(query: str) -> str | None:
    """'How many days of annual leave?' → 'How | many | days | of | annual | leave' (None if no words).
    Postgres then stems each word and drops stop words; a word that is *only* stop words yields an empty query."""
    words = {w.strip(".-") for w in _WORD.findall(query)}
    words.discard("")
    return " | ".join(sorted(words)) or None


def keyword_query(tenant: TenantContext, query: str, k: int) -> Select | None:
    q = or_query(query)
    if q is None:
        return None
    tsq = func.to_tsquery("english", q)
    rank = func.ts_rank_cd(Chunk.tsv, tsq).label("rank")
    # Chunk.id breaks ties: OR queries give many chunks the same ts_rank_cd, and without a tie-breaker Postgres returns
    # them in plan order, so the top-k changed when the plan changed (found by the RLS benchmark, note 11).
    return (
        searchable_chunks(tenant)
        .add_columns(rank)
        .where(Chunk.tsv.op("@@")(tsq))
        .order_by(rank.desc(), Chunk.id)
        .limit(k)
    )


async def keyword_search(session: AsyncSession, tenant: TenantContext, query: str, k: int) -> list[Candidate]:
    stmt = keyword_query(tenant, query, k)
    if stmt is None:
        return []
    rows = (await session.execute(stmt)).all()
    return [row_to_candidate(r, score=float(r.rank), retriever="keyword", rank=i) for i, r in enumerate(rows, 1)]
