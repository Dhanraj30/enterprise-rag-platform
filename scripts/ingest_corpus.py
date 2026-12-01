"""Load the synthetic corpus for both demo tenants and index it.

    uv run python -m scripts.ingest_corpus            # upload + run worker until the queue is empty
    uv run python -m scripts.ingest_corpus --no-wait  # upload only; let the compose worker index

Goes through the same service layer as the HTTP API, so everything (hashing, dedupe, classification sniffing,
job creation) behaves exactly as for a real upload. Re-running is safe: duplicates are skipped.
"""

import argparse
import asyncio
import time
from pathlib import Path
from uuid import UUID

from sqlalchemy import select

from app import db, worker
from app.auth import TenantContext
from app.config import get_settings
from app.deps import get_storage
from app.models import ApiKey, Role, Tenant
from app.services.documents import SUPPORTED_TYPES, create_from_upload

CORPUS = Path(__file__).resolve().parents[1] / "datasets" / "corpus"
SKIP = {"FACTS.md", "DESIGN.md", "DESIGN-expansion.md"}
SKIP_DIRS = {"_source"}  # markdown sources of rendered PDF/DOCX folders


async def tenant_context(session, slug: str) -> TenantContext:
    tenant = await session.scalar(select(Tenant).where(Tenant.slug == slug))
    if tenant is None:
        raise SystemExit(f"tenant {slug!r} missing: run `uv run python -m scripts.seed` first")
    key = await session.scalar(select(ApiKey).where(ApiKey.tenant_id == tenant.id, ApiKey.role == Role.ADMIN))
    return TenantContext(tenant_id=tenant.id, role=Role.ADMIN, api_key_id=key.id if key else UUID(int=0))


async def main(wait: bool) -> None:
    settings = get_settings()
    await db.init_engine(settings.database_url)
    assert db.SessionLocal is not None
    storage = get_storage()
    max_bytes = settings.max_upload_mb * 1024 * 1024

    uploaded = skipped = 0
    async with db.SessionLocal() as session:
        for tenant_dir in sorted(p for p in CORPUS.iterdir() if p.is_dir()):
            tenant = await tenant_context(session, tenant_dir.name)
            for path in sorted(tenant_dir.rglob("*")):
                if not path.is_file() or path.name in SKIP or path.suffix.lower() not in SUPPORTED_TYPES:
                    continue
                if SKIP_DIRS & set(path.relative_to(tenant_dir).parts):
                    continue
                result = await create_from_upload(
                    session, storage, tenant, filename=path.name, data=path.read_bytes(), max_bytes=max_bytes
                )
                if result.duplicate:
                    skipped += 1
                else:
                    uploaded += 1
            print(f"{tenant_dir.name}: done")
    print(f"uploaded {uploaded}, skipped {skipped} duplicates")

    if wait:
        t = time.time()
        n = await worker.run_once()
        print(f"worker processed {n} jobs in {time.time() - t:.1f}s")

    await db.dispose_engine()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-wait", action="store_true", help="only enqueue; do not run the worker inline")
    args = ap.parse_args()
    asyncio.run(main(wait=not args.no_wait))
