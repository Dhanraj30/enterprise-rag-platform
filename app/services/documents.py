"""Document lifecycle: upload → (dedupe) → store bytes → create document/version/job rows.

Why a service module instead of logic in the router: the same operations are needed by the API, by the
corpus-ingest script, and by tests, and none of those should know about HTTP.
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app import cache, tracing
from app.auth import TenantContext
from app.models import Chunk, Classification, Document, DocumentStatus, DocumentVersion, IngestionJob, JobStatus
from app.storage import FileStorage, object_key

# Extension → canonical MIME type. We trust the file extension + our own parsers, not the client's
# Content-Type header, which is trivially spoofed and often wrong (e.g. "application/octet-stream").
SUPPORTED_TYPES: dict[str, str] = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".md": "text/markdown",
    ".txt": "text/plain",
}

_CLASSIFICATION_LINE = re.compile(r"^\s*classification:\s*(public|internal|confidential|restricted)\b", re.I)


class UnsupportedFileType(ValueError):
    pass


class FileTooLarge(ValueError):
    pass


@dataclass(frozen=True)
class UploadResult:
    document: Document
    job: IngestionJob | None
    duplicate: bool


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def detect_mime(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    try:
        return SUPPORTED_TYPES[ext]
    except KeyError:
        raise UnsupportedFileType(
            f"Unsupported file type {ext or '(none)'}; allowed: {sorted(SUPPORTED_TYPES)}"
        ) from None


def sniff_classification(data: bytes, mime_type: str) -> Classification | None:
    """Text documents in our corpus start with 'Classification: <level>'. Honour it when present."""
    if not mime_type.startswith("text/"):
        return None
    first_line = data[:200].decode("utf-8", errors="ignore").splitlines()[:1]
    if not first_line:
        return None
    m = _CLASSIFICATION_LINE.match(first_line[0])
    return Classification(m.group(1).lower()) if m else None


async def create_from_upload(
    session: AsyncSession,
    storage: FileStorage,
    tenant: TenantContext,
    *,
    filename: str,
    data: bytes,
    max_bytes: int,
    classification: Classification | None = None,
) -> UploadResult:
    if len(data) > max_bytes:
        raise FileTooLarge(f"File is {len(data)} bytes; limit is {max_bytes}")
    mime_type = detect_mime(filename)
    content_hash = sha256_hex(data)

    # Idempotency: same bytes from the same tenant → the existing document, no new job.
    existing = await session.scalar(
        select(Document)
        .options(selectinload(Document.versions))
        .where(Document.tenant_id == tenant.tenant_id, Document.content_hash == content_hash)
    )
    if existing is not None:
        return UploadResult(document=existing, job=None, duplicate=True)

    # IDs are generated here, not by the DB, because the storage key needs the document id *before* the row
    # exists. (The column default only fires at INSERT time, so `document.id` would be None until flush.)
    document_id = uuid4()
    version_id = uuid4()
    document = Document(
        id=document_id,
        tenant_id=tenant.tenant_id,
        title=Path(filename).name,
        mime_type=mime_type,
        content_hash=content_hash,
        status=DocumentStatus.PENDING,
        classification=classification or sniff_classification(data, mime_type) or Classification.INTERNAL,
    )
    version = DocumentVersion(
        id=version_id,
        document=document,
        version=1,
        object_key=object_key(tenant.tenant_id, document_id, 1, filename),
        size_bytes=len(data),
        checksum=content_hash,
    )
    job = IngestionJob(
        tenant_id=tenant.tenant_id,
        document_version_id=version_id,
        status=JobStatus.QUEUED,
        traceparent=tracing.traceparent(),
    )

    # Bytes first, rows second. If the DB write fails the orphan file is harmless and cheap to clean up;
    # the reverse (row without bytes) would be a job that can never succeed.
    await storage.put(version.object_key, data)
    session.add_all([document, version, job])
    await session.commit()
    await session.refresh(document, attribute_names=["versions"])
    return UploadResult(document=document, job=job, duplicate=False)


class DuplicateContent(ValueError):
    """The new bytes already belong to a *different* document of this tenant."""


async def create_new_version(
    session: AsyncSession,
    storage: FileStorage,
    tenant: TenantContext,
    document: Document,
    *,
    filename: str,
    data: bytes,
    max_bytes: int,
) -> UploadResult:
    """Replace a document's content: version N+1 + a job. The old version stays searchable until the new one is
    indexed; the pipeline then retires it atomically (valid_to + chunks deleted). Same bytes as the current
    version → no-op duplicate."""
    if len(data) > max_bytes:
        raise FileTooLarge(f"File is {len(data)} bytes; limit is {max_bytes}")
    mime_type = detect_mime(filename)
    content_hash = sha256_hex(data)
    current = max(document.versions, key=lambda v: v.version) if document.versions else None
    if current is not None and current.checksum == content_hash:
        return UploadResult(document=document, job=None, duplicate=True)

    other = await session.scalar(
        select(Document.id).where(
            Document.tenant_id == tenant.tenant_id,
            Document.content_hash == content_hash,
            Document.id != document.id,
        )
    )
    if other is not None:
        raise DuplicateContent(f"these bytes already belong to document {other}")

    next_version = (current.version + 1) if current else 1
    version_id = uuid4()
    version = DocumentVersion(
        id=version_id,
        document_id=document.id,
        version=next_version,
        object_key=object_key(tenant.tenant_id, document.id, next_version, filename),
        size_bytes=len(data),
        checksum=content_hash,
    )
    job = IngestionJob(
        tenant_id=tenant.tenant_id,
        document_version_id=version_id,
        status=JobStatus.QUEUED,
        traceparent=tracing.traceparent(),
    )
    document.content_hash = content_hash
    document.mime_type = mime_type
    document.status = DocumentStatus.PROCESSING if document.status == DocumentStatus.INDEXED else DocumentStatus.PENDING
    sniffed = sniff_classification(data, mime_type)
    if sniffed is not None:
        document.classification = sniffed

    await storage.put(version.object_key, data)
    session.add_all([version, job])
    await session.commit()
    # Full refresh: `updated_at` is set server-side (onupdate=now()) and is expired after commit; reading it later
    # from pydantic would trigger an implicit lazy load, which async SQLAlchemy cannot do (MissingGreenlet).
    await session.refresh(document)
    await session.refresh(document, attribute_names=["versions"])
    return UploadResult(document=document, job=job, duplicate=False)


async def get_document(session: AsyncSession, tenant: TenantContext, document_id: UUID) -> Document | None:
    """Tenant-scoped fetch. A document belonging to another tenant is indistinguishable from a missing one."""
    return await session.scalar(
        select(Document)
        .options(selectinload(Document.versions))
        .where(Document.id == document_id, Document.tenant_id == tenant.tenant_id)
    )


async def list_documents(
    session: AsyncSession, tenant: TenantContext, *, limit: int, offset: int
) -> tuple[list[Document], int]:
    base = select(Document).where(Document.tenant_id == tenant.tenant_id)
    total = await session.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = await session.scalars(
        base.options(selectinload(Document.versions)).order_by(Document.created_at.desc()).limit(limit).offset(offset)
    )
    return list(rows), total


async def jobs_for_document(session: AsyncSession, document: Document) -> list[IngestionJob]:
    version_ids = [v.id for v in document.versions]
    if not version_ids:
        return []
    rows = await session.scalars(
        select(IngestionJob)
        .where(IngestionJob.document_version_id.in_(version_ids))
        .order_by(IngestionJob.created_at.desc())
    )
    return list(rows)


async def chunk_count(session: AsyncSession, document: Document) -> int:
    version_ids = [v.id for v in document.versions]
    if not version_ids:
        return 0
    return await session.scalar(select(func.count(Chunk.id)).where(Chunk.document_version_id.in_(version_ids))) or 0


async def delete_document(session: AsyncSession, storage: FileStorage, document: Document) -> None:
    """Remove bytes and rows. ON DELETE CASCADE takes versions, chunks and jobs with the document row,
    in the same transaction, so there is no window where a deleted document is still retrievable."""
    keys = [v.object_key for v in document.versions]
    tenant_id = document.tenant_id
    await session.delete(document)
    await session.commit()
    await cache.bump_corpus_version(tenant_id)  # cached answers citing this document must not be served again
    for key in keys:  # after commit: if this fails we leak a file, never a retrievable chunk
        await storage.delete(key)
