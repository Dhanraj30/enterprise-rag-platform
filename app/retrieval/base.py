"""Shared retrieval types and the one query that every retriever is built on.

`searchable_chunks(tenant)` encodes the authorization + freshness rules once, so dense and keyword search cannot
disagree about *which* chunks are allowed to be seen:
- tenant_id matches the caller's verified tenant
- the chunk belongs to an indexed, current (valid_to IS NULL) document version
- restricted documents are excluded unless the caller's role may read them (spec 6.6)
"""

from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import Select, select

from app.auth import TenantContext
from app.models import Chunk, Classification, Document, DocumentVersion


@dataclass
class Candidate:
    chunk_id: UUID
    document_id: UUID
    document_title: str
    section_path: str | None
    page_number: int | None
    text: str
    score: float
    retriever_ranks: dict[str, int] = field(default_factory=dict)


def searchable_chunks(tenant: TenantContext) -> Select:
    stmt = (
        select(
            Chunk.id.label("chunk_id"),
            Document.id.label("document_id"),
            Document.title.label("document_title"),
            Chunk.section_path,
            Chunk.page_number,
            Chunk.text,
        )
        .join(DocumentVersion, DocumentVersion.id == Chunk.document_version_id)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(
            Chunk.tenant_id == tenant.tenant_id,  # redundant with Document.tenant_id, on purpose: defence in depth
            Document.tenant_id == tenant.tenant_id,
            DocumentVersion.indexed_at.is_not(None),
            DocumentVersion.valid_to.is_(None),
        )
    )
    if not tenant.can_read_restricted():
        stmt = stmt.where(Document.classification != Classification.RESTRICTED)
    return stmt


def row_to_candidate(row, score: float, retriever: str, rank: int) -> Candidate:
    return Candidate(
        chunk_id=row.chunk_id,
        document_id=row.document_id,
        document_title=row.document_title,
        section_path=row.section_path,
        page_number=row.page_number,
        text=row.text,
        score=score,
        retriever_ranks={retriever: rank},
    )
