"""The ingestion pipeline for one document version: bytes → blocks → chunks → embeddings → rows.

Atomicity rule (spec 6.1 step 10): a version is marked indexed only when *all* its chunks are stored, in the
same transaction. Either the whole version becomes searchable or none of it does. Re-running the pipeline for a
version is safe: existing chunks are deleted first, so a retried job cannot produce duplicates.
"""

import asyncio
import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app import cache, tracing
from app.config import get_settings
from app.embeddings import EmbeddingProvider
from app.ingestion.chunking import chunk_blocks
from app.ingestion.metadata import extract_content_date
from app.ingestion.parsers import parse
from app.models import Chunk, DocumentStatus, DocumentVersion
from app.storage import FileStorage

log = logging.getLogger(__name__)

EMBED_BATCH = 64


async def ingest_version(
    session: AsyncSession,
    storage: FileStorage,
    embedder: EmbeddingProvider,
    version_id: UUID,
) -> int:
    """Index one document version. Returns the number of chunks written. Raises on any failure."""
    settings = get_settings()
    version = await session.scalar(
        select(DocumentVersion).options(selectinload(DocumentVersion.document)).where(DocumentVersion.id == version_id)
    )
    if version is None:
        raise LookupError(f"document version {version_id} not found")
    document = version.document

    tracing.set_attrs(**{"document.mime_type": document.mime_type, "document.version": version.version})

    # 1. bytes → blocks → chunk drafts (pure CPU; parsing is fast enough to stay on the loop for now)
    with tracing.span("ingest.load") as sp:
        data = await storage.get(version.object_key)
        sp.set_attribute("bytes", len(data))
    with tracing.span("ingest.parse", mime_type=document.mime_type) as sp:
        blocks = parse(data, document.mime_type)
        sp.set_attribute("blocks", len(blocks))
    with tracing.span("ingest.chunk", size=settings.chunk_size_tokens, overlap=settings.chunk_overlap_tokens) as sp:
        drafts = chunk_blocks(blocks, size=settings.chunk_size_tokens, overlap=settings.chunk_overlap_tokens)
        sp.set_attribute("chunks", len(drafts))
    if not drafts:
        raise ValueError("document produced no text chunks")
    found = extract_content_date("\n".join(b.text for b in blocks), document.title)
    version.content_date, version.content_date_kind = found if found else (None, None)

    # 2. embeddings, batched, off the event loop (ONNX inference is CPU-bound and synchronous)
    vectors: list[list[float]] = []
    with tracing.span("ingest.embed", chunks=len(drafts), batch_size=EMBED_BATCH, model=type(embedder).__name__):
        for i in range(0, len(drafts), EMBED_BATCH):
            batch = [d.text for d in drafts[i : i + EMBED_BATCH]]
            vectors.extend(await asyncio.to_thread(embedder.embed_documents, batch))
    if any(len(v) != embedder.dim for v in vectors):
        raise ValueError(f"embedding dimension mismatch; expected {embedder.dim}")

    # 3. one transaction: replace chunks, mark indexed
    with tracing.span("ingest.store", chunks=len(drafts)) as store:
        await session.execute(delete(Chunk).where(Chunk.document_version_id == version.id))
        session.add_all(
            Chunk(
                tenant_id=document.tenant_id,
                document_version_id=version.id,
                chunk_index=d.index,
                text=d.text,
                token_count=d.token_count,
                page_number=d.page_number,
                section_path=d.section_path,
                embedding=vec,
            )
            for d, vec in zip(drafts, vectors, strict=True)
        )
        now = datetime.now(UTC)
        version.indexed_at = now
        if version.valid_to is not None:  # a retired version being re-run should not come back to life
            version.valid_to = None
        # Retire every other version of this document in the same transaction: set valid_to and drop their chunks.
        # No window exists where old and new chunks are both retrievable, or neither is (spec DoD: no stale chunks).
        older_ids = (
            await session.scalars(
                select(DocumentVersion.id).where(
                    DocumentVersion.document_id == document.id, DocumentVersion.id != version.id
                )
            )
        ).all()
        store.set_attribute("retired_versions", len(older_ids))
        if older_ids:
            await session.execute(delete(Chunk).where(Chunk.document_version_id.in_(older_ids)))
            await session.execute(
                update(DocumentVersion)
                .where(DocumentVersion.id.in_(older_ids), DocumentVersion.valid_to.is_(None))
                .values(valid_to=now)
            )
        document.status = DocumentStatus.INDEXED
        await session.commit()
    # What this tenant can retrieve just changed → every cached answer for the tenant is now unreachable.
    # After commit, never before: a bump for content that then rolls back would only cost a cache miss, but a
    # bump that happens *before* the new chunks are visible could cache an answer built from the old content.
    await cache.bump_corpus_version(document.tenant_id)
    log.info("indexed version %s (%s): %d chunks", version.id, document.title, len(drafts))
    return len(drafts)
