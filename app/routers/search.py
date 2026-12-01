"""POST /search: retrieval only (no generation yet). Returns ranked chunks with citation metadata."""

from fastapi import APIRouter

from app.deps import DbSession
from app.embeddings import get_embedding_provider
from app.ratelimit import LimitedTenant
from app.rerank import get_reranker
from app.retrieval.service import search
from app.schemas import SearchHit, SearchRequest, SearchResponse

router = APIRouter(tags=["search"])


@router.post("/search", response_model=SearchResponse)
async def search_endpoint(tenant: LimitedTenant, session: DbSession, body: SearchRequest) -> SearchResponse:
    result = await search(
        session,
        tenant,
        body.query,
        embedder=get_embedding_provider(),
        reranker=get_reranker(),
        mode=body.mode,  # type: ignore[arg-type]  (validated by the schema's regex)
        top_k=body.top_k,
        rerank=body.rerank,
    )
    return SearchResponse(
        query=body.query,
        mode=result.mode,
        reranked=result.reranked,
        latency_ms=round(result.latency_ms, 1),
        hits=[
            SearchHit(
                chunk_id=c.chunk_id,
                document_id=c.document_id,
                document_title=c.document_title,
                section_path=c.section_path,
                page_number=c.page_number,
                text=c.text,
                score=round(c.score, 4),
                retriever_ranks=c.retriever_ranks,
            )
            for c in result.hits
        ],
    )
