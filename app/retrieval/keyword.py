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

from sqlalchemy import func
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


async def keyword_search(session: AsyncSession, tenant: TenantContext, query: str, k: int) -> list[Candidate]:
    q = or_query(query)
    if q is None:
        return []
    tsq = func.to_tsquery("english", q)
    rank = func.ts_rank_cd(Chunk.tsv, tsq).label("rank")
    stmt = searchable_chunks(tenant).add_columns(rank).where(Chunk.tsv.op("@@")(tsq)).order_by(rank.desc()).limit(k)
    rows = (await session.execute(stmt)).all()
    return [row_to_candidate(r, score=float(r.rank), retriever="keyword", rank=i) for i, r in enumerate(rows, 1)]
