"""Pydantic response/request models: the API contract, separate from the ORM."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models import Classification, DocumentStatus, JobStatus


class DocumentVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version: int
    size_bytes: int
    indexed_at: datetime | None
    created_at: datetime


class IngestionJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: JobStatus
    attempts: int
    last_error: str | None
    created_at: datetime
    finished_at: datetime | None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    mime_type: str
    status: DocumentStatus
    classification: Classification
    content_hash: str
    created_at: datetime
    updated_at: datetime
    versions: list[DocumentVersionOut] = []


class DocumentDetailOut(DocumentOut):
    jobs: list[IngestionJobOut] = []
    chunk_count: int = 0


class UploadResponse(BaseModel):
    document: DocumentOut
    job_id: UUID | None  # None when the upload was a duplicate and nothing new was queued
    duplicate: bool


class DocumentListOut(BaseModel):
    items: list[DocumentOut]
    total: int


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    mode: str = Field(default="hybrid", pattern="^(dense|keyword|hybrid)$")
    top_k: int = Field(default=5, ge=1, le=50)
    rerank: bool = True


class SearchHit(BaseModel):
    chunk_id: UUID
    document_id: UUID
    document_title: str
    section_path: str | None
    page_number: int | None
    text: str
    score: float
    retriever_ranks: dict[str, int] = {}  # e.g. {"dense": 1, "keyword": 4}


class SearchResponse(BaseModel):
    query: str
    mode: str
    reranked: bool
    hits: list[SearchHit]
    latency_ms: float
