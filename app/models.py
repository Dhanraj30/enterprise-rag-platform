"""ORM models (SQLAlchemy 2 typed style).

Every tenant-owned table carries `tenant_id`. That column is the backbone of isolation: every query is
scoped by it, and a later migration adds Postgres row-level security on top.

Status fields are Python StrEnums stored as plain VARCHAR (native_enum=False). Native Postgres enums are
painful to alter in migrations; a varchar + application-level enum is simpler and just as safe here.
"""

import enum
import uuid
from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    Computed,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Dimension of the embedding model (BAAI/bge-small-en-v1.5 = 384). Changing the model means a migration
# that drops and recreates the column + index and re-embeds everything, so it is a deliberate constant.
EMBEDDING_DIM = 384


class Base(DeclarativeBase):
    pass


# --- shared column helpers ------------------------------------------------------------------


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def created_at_col() -> Mapped[datetime]:
    # server_default=func.now(): the DB stamps the time, so it is consistent across API and worker.
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def updated_at_col() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


# --- enums ------------------------------------------------------------------------------------


class Role(enum.StrEnum):
    MEMBER = "member"  # regular employee
    HR_ADMIN = "hr_admin"  # may read restricted HR docs
    EXEC = "exec"  # may read everything restricted
    ADMIN = "admin"  # tenant administrator (manage sources/users)


class DocumentStatus(enum.StrEnum):
    PENDING = "pending"  # uploaded, no version indexed yet
    PROCESSING = "processing"
    INDEXED = "indexed"
    FAILED = "failed"


class Classification(enum.StrEnum):
    """Data classification (spec 6.6). Retrieval filters on it: only hr_admin/exec see RESTRICTED."""

    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    RESTRICTED = "restricted"


class JobStatus(enum.StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"  # will be retried
    DEAD = "dead"  # retries exhausted; needs a human


def str_enum(e: type[enum.StrEnum]) -> Enum:
    return Enum(e, native_enum=False, length=20, values_callable=lambda x: [m.value for m in x])


# --- tables -----------------------------------------------------------------------------------


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = uuid_pk()
    slug: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = created_at_col()

    api_keys: Mapped[list["ApiKey"]] = relationship(back_populates="tenant")


class ApiKey(Base):
    """A bearer credential for one tenant with one role.

    We store only the SHA-256 of the key. If the DB leaks, the keys do not.
    The plaintext is shown exactly once, when the key is created.
    """

    __tablename__ = "api_keys"

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    role: Mapped[Role] = mapped_column(str_enum(Role), nullable=False, default=Role.MEMBER)
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = created_at_col()
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    tenant: Mapped[Tenant] = relationship(back_populates="api_keys")


class Document(Base):
    """A logical document (e.g. 'leave-policy.md'). Its content lives in DocumentVersion rows."""

    __tablename__ = "documents"
    __table_args__ = (
        # Idempotent uploads: the same bytes uploaded twice by the same tenant map to one document.
        UniqueConstraint("tenant_id", "content_hash", name="uq_documents_tenant_content_hash"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)  # sha256 hex
    status: Mapped[DocumentStatus] = mapped_column(
        str_enum(DocumentStatus), nullable=False, default=DocumentStatus.PENDING
    )
    source_type: Mapped[str] = mapped_column(String(30), nullable=False, default="upload")
    classification: Mapped[Classification] = mapped_column(
        str_enum(Classification), nullable=False, default=Classification.INTERNAL
    )
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    versions: Mapped[list["DocumentVersion"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", order_by="DocumentVersion.version"
    )


class DocumentVersion(Base):
    """One uploaded file. Re-uploading changed content creates version n+1."""

    __tablename__ = "document_versions"
    __table_args__ = (UniqueConstraint("document_id", "version", name="uq_document_versions_doc_ver"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    object_key: Mapped[str] = mapped_column(String(500), nullable=False)  # where the bytes live
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The date the content speaks for (app/ingestion/metadata.py): shown on every evidence block so the model can
    # order sources in time. kind = effective | updated | dated. NULL when the document states no date.
    content_date: Mapped[date | None] = mapped_column(Date)
    content_date_kind: Mapped[str | None] = mapped_column(String(16))
    valid_from: Mapped[datetime] = created_at_col()
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()

    document: Mapped[Document] = relationship(back_populates="versions")
    chunks: Mapped[list["Chunk"]] = relationship(back_populates="document_version", cascade="all, delete-orphan")


class IngestionJob(Base):
    __tablename__ = "ingestion_jobs"

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[JobStatus] = mapped_column(str_enum(JobStatus), nullable=False, default=JobStatus.QUEUED)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    last_error: Mapped[str | None] = mapped_column(Text)
    # Retry scheduling: the worker only claims jobs whose run_after <= now(). Backoff pushes this forward.
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # W3C traceparent of the request that queued the job (note 12). The worker's span links back to it, so the
    # upload request and the indexing it caused can be found from each other although they run in different
    # processes, seconds or minutes apart. NULL when tracing is off.
    traceparent: Mapped[str | None] = mapped_column(String(64))

    document_version: Mapped[DocumentVersion] = relationship()


class QueryLog(Base):
    """One row per /ask call: what was asked, whether we abstained, what it cost. Feeds M5's cost/latency metrics
    and ops dashboards. The question is stored (truncated) because error analysis needs it; redact in M7 if required."""

    __tablename__ = "query_logs"

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    api_key_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    question: Mapped[str] = mapped_column(String(2000), nullable=False)
    mode: Mapped[str] = mapped_column(String(20), nullable=False)
    abstained: Mapped[bool] = mapped_column(Boolean, nullable=False)
    abstain_reason: Mapped[str | None] = mapped_column(String(40))
    citation_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    dropped_citation_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # validated source disagreements in the answer (note 08) — a documentation-debt signal for admins
    conflict_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # prompt-injection monitoring (note 10): evidence passages with instruction-like text; links removed from answers
    flagged_evidence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    removed_link_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    hits_considered: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    best_score: Mapped[float | None] = mapped_column(Float)
    llm_provider: Mapped[str | None] = mapped_column(String(30))
    llm_model: Mapped[str | None] = mapped_column(String(100))
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost_usd: Mapped[float | None] = mapped_column(Float)
    retrieval_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    llm_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    cache_hit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    created_at: Mapped[datetime] = created_at_col()


class Chunk(Base):
    """A retrievable piece of a document version.

    Two search columns live here:
    - `embedding vector(384)`: dense vector from the embedding model, searched with cosine distance via an HNSW index.
    - `tsv tsvector`: Postgres full-text representation of `text`, GENERATED by the DB from `text`
      (so it can never be out of sync), searched with a GIN index. This is our sparse / keyword retriever.
    """

    __tablename__ = "chunks"
    __table_args__ = (
        UniqueConstraint("document_version_id", "chunk_index", name="uq_chunks_version_index"),
        Index("ix_chunks_tenant_version", "tenant_id", "document_version_id"),
        # HNSW = graph-based approximate nearest neighbour index. vector_cosine_ops because we search with
        # the cosine distance operator `<=>`. m / ef_construction are pgvector defaults (16 / 64).
        Index(
            "ix_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index("ix_chunks_tsv_gin", "tsv", postgresql_using="gin"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer)
    section_path: Mapped[str | None] = mapped_column(String(500))  # e.g. "Leave policy > Carry-over"
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    tsv: Mapped[str | None] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', text)", persisted=True), nullable=True
    )
    created_at: Mapped[datetime] = created_at_col()

    document_version: Mapped[DocumentVersion] = relationship(back_populates="chunks")
