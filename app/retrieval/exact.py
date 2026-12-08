"""Exact-identifier retrieval.

The eval showed why this exists: `INC-2026-003` is split by the Postgres text parser into `inc`, `2026`, `003`, so
every incident matches the first two tokens and the right one does not win. Embeddings are no help either —
identifiers carry almost no semantic signal. So when a query contains identifier-shaped tokens (letters+digits with
hyphens/dots/underscores, or all-caps codes), we run a literal substring match on chunk text and feed it into RRF as
a third retriever. It is cheap (the candidate set is tiny) and precise.

Identifier shapes handled: INC-2026-003, FLEET-4821, fleet.telemetry.v2, v4.3, L5, Pick-2, ap-south-1.
"""

import re

from sqlalchemy import func, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import TenantContext
from app.models import Chunk
from app.retrieval.base import Candidate, row_to_candidate, searchable_chunks

# token containing a digit and at least one letter, or letters joined to digits by - . _
_IDENT = re.compile(
    r"\b(?=[A-Za-z0-9._-]*\d)(?=[A-Za-z0-9._-]*[A-Za-z])[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)+\b|\b[A-Z][A-Za-z]?\d{1,4}\b"
)
_CODE_WORDS = {"v1", "v2", "v3", "v4"}  # too common alone to be identifiers


def extract_identifiers(query: str) -> list[str]:
    seen: list[str] = []
    for m in _IDENT.finditer(query):
        tok = m.group(0).strip(".-_")
        if len(tok) < 2 or tok.lower() in _CODE_WORDS:
            continue
        if tok not in seen:
            seen.append(tok)
    return seen


async def exact_search(session: AsyncSession, tenant: TenantContext, identifiers: list[str], k: int) -> list[Candidate]:
    if not identifiers:
        return []
    conds = [func.lower(Chunk.text).like(f"%{ident.lower()}%") for ident in identifiers]
    # score = how many of the identifiers appear (computed in Python below); ties → shorter chunk (denser mention)
    stmt = (
        searchable_chunks(tenant)
        .add_columns(func.length(Chunk.text).label("len"))
        .where(or_(*conds))
        .order_by(func.length(Chunk.text), Chunk.id)  # id: deterministic ties (note 11)
        .limit(k)
    )
    rows = (await session.execute(stmt)).all()
    out: list[Candidate] = []
    for i, r in enumerate(rows, 1):
        text_l = r.text.lower()
        matched = sum(1 for ident in identifiers if ident.lower() in text_l)
        out.append(row_to_candidate(r, score=float(matched), retriever="exact", rank=i))
    out.sort(key=lambda c: (-c.score, len(c.text), str(c.chunk_id)))
    for i, c in enumerate(out, 1):
        c.retriever_ranks["exact"] = i
    return out
