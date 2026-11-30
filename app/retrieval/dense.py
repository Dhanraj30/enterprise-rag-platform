"""Dense (vector) retrieval: nearest chunks by cosine distance, via the HNSW index.

`<=>` is pgvector's cosine distance operator (0 = identical direction, 2 = opposite). We report
similarity = 1 - distance so that higher is better, like every other score in the system.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import TenantContext
from app.models import Chunk
from app.retrieval.base import Candidate, row_to_candidate, searchable_chunks


async def dense_search(
    session: AsyncSession, tenant: TenantContext, query_vector: list[float], k: int
) -> list[Candidate]:
    distance = Chunk.embedding.cosine_distance(query_vector).label("distance")
    stmt = (
        searchable_chunks(tenant).add_columns(distance).where(Chunk.embedding.is_not(None)).order_by(distance).limit(k)
    )
    rows = (await session.execute(stmt)).all()
    return [
        row_to_candidate(r, score=1.0 - float(r.distance), retriever="dense", rank=i) for i, r in enumerate(rows, 1)
    ]
