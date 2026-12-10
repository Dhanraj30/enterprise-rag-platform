"""Pydantic response/request models: the API contract, separate from the ORM."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models import Classification, DocumentStatus, JobStatus


class DocumentVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version: int
    size_bytes: int
    indexed_at: datetime | None
    valid_to: datetime | None = None  # set when a newer version replaced this one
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
    rerank: bool | None = None  # None → server default (RERANK_ENABLED)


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


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    mode: str = Field(default="hybrid", pattern="^(dense|keyword|hybrid)$")
    top_k: int = Field(default=8, ge=1, le=20)
    include_trace: bool = True


class CitationOut(BaseModel):
    n: int
    chunk_id: UUID
    document_id: UUID
    document_title: str
    section_path: str | None
    page_number: int | None
    excerpt: str


class ConflictClaimOut(BaseModel):
    value: str
    n: int  # evidence number; the same n appears in `citations`
    document_title: str
    content_date: date | None = None


class ConflictOut(BaseModel):
    """Sources that disagree, validated server-side (≥ 2 documents, values that differ). A UI shows this as a
    "sources disagree" banner with links to both documents."""

    topic: str
    claims: list[ConflictClaimOut]
    resolved_by: int | None  # evidence number of the source that explicitly replaces the others; None = unresolved


class ExcludedOut(BaseModel):
    document_title: str
    reason: str


class MultiPartOut(BaseModel):
    """How a question that looks multi-part was searched (M6, note 14). No question or document text beyond the
    planner's sub-queries, which are derived from the caller's own question."""

    signals: list[str]  # names of the gate patterns the question matched (planner.MULTI_PART_SIGNALS)
    reranked: bool  # its candidates got a cross-encoder pass (MULTI_PART_RERANK)
    search_queries: list[str] = []  # planner sub-queries, each searched separately (QUERY_PLANNER)
    planner_tokens: int = 0  # included in usage
    planner_error: str | None = None  # the planner failed: only the question itself was searched


class ContextTraceOut(BaseModel):
    included: list[int]
    included_titles: list[str]
    excluded: list[ExcludedOut]
    budget_tokens: int
    used_tokens: int
    multi_part: MultiPartOut | None = None  # None: one-part question (default: older cached answers still load)


class AskResponse(BaseModel):
    question: str
    answer: str
    abstained: bool
    abstain_reason: str | None
    confidence: str
    citations: list[CitationOut]
    dropped_citations: list[int]
    conflicts: list[ConflictOut] = []  # default: cached answers from before this field existed still load
    flagged_evidence: list[int] = []  # evidence [n] containing instruction-like text (prompt-injection detection)
    removed_links: int = 0  # images, URLs, emails removed: not quoted in any unflagged evidence passage (note 10)
    context: ContextTraceOut | None
    provider: str | None
    model: str | None
    usage: dict[str, float | int | None]
    latency_ms: dict[str, float]
    cached: bool = False  # served from the Redis answer cache (0 tokens)
