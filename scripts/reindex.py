"""Re-run the ingestion pipeline for current document versions, after a parser / chunker / embedding change.

    uv run python -m scripts.reindex                         # every current version, all tenants
    uv run python -m scripts.reindex --mime application/pdf  # only PDFs (e.g. after the heading-detection change)
    uv run python -m scripts.reindex --tenant acme

Why a separate operation: re-uploading would be rejected as duplicate content (same checksum) and would create a
new version number for what is the same document. Re-indexing keeps the version and rebuilds what we *derive*
from its bytes — blocks, chunks, embeddings, metadata (content_date). `ingest_version` is idempotent: it deletes
the version's chunks and writes the new ones in one transaction, so a version is never half re-indexed, and
search keeps serving the old chunks until the commit. Each commit bumps the tenant's corpus version, so cached
answers built on the old chunks become unreachable (note 07).
"""

import argparse
import asyncio
import time

from sqlalchemy import select

from app import cache, db
from app.config import get_settings
from app.deps import get_storage
from app.embeddings import get_embedding_provider
from app.ingestion.pipeline import ingest_version
from app.models import Document, DocumentVersion, Tenant


async def main(mime: str | None, tenant_slug: str | None) -> None:
    s = get_settings()
    await db.init_engine(s.database_url)
    await cache.init_redis(s.redis_url)
    assert db.SessionLocal is not None
    embedder = get_embedding_provider()
    async with db.SessionLocal() as session:
        stmt = (
            select(DocumentVersion.id, Document.title)
            .join(Document, Document.id == DocumentVersion.document_id)
            .join(Tenant, Tenant.id == Document.tenant_id)
            .where(DocumentVersion.valid_to.is_(None), DocumentVersion.indexed_at.is_not(None))
            .order_by(Tenant.slug, Document.title)
        )
        if mime:
            stmt = stmt.where(Document.mime_type == mime)
        if tenant_slug:
            stmt = stmt.where(Tenant.slug == tenant_slug)
        versions = (await session.execute(stmt)).all()

    print(f"re-indexing {len(versions)} document versions")
    t0, chunks, failed = time.perf_counter(), 0, 0
    for version_id, title in versions:
        async with db.SessionLocal() as session:  # one session per version: a failure cannot poison the next
            try:
                chunks += await ingest_version(session, get_storage(), embedder, version_id)
            except Exception as e:  # report and continue; the old chunks stay searchable (nothing was committed)
                failed += 1
                await session.rollback()
                print(f"  FAILED {title}: {e}")
    print(f"done: {len(versions) - failed} versions, {chunks} chunks, {failed} failed, {time.perf_counter() - t0:.1f}s")
    await cache.close_redis()
    await db.dispose_engine()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mime", default=None)
    ap.add_argument("--tenant", default=None)
    a = ap.parse_args()
    asyncio.run(main(a.mime, a.tenant))
