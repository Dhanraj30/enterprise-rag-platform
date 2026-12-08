"""Deployment behaviour (single-container demo on an ephemeral disk, platform-style URLs): the database URL is
normalised, the worker loop survives a failing round and can run inside the API process, and the corpus loader
restores files a restart wiped before they were indexed. Start-up runs every step in one process, in order."""

import asyncio

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update

from app import db, worker
from app.config import Settings
from app.deps import get_storage
from app.models import Document, DocumentStatus, DocumentVersion, IngestionJob, JobStatus
from scripts import boot, ingest_corpus, seed
from scripts.ingest_corpus import restore_if_lost
from tests.conftest import TenantFixture

DOC = b"Classification: Internal\n\n# Travel policy\n\nEconomy class for flights under six hours.\n"


@pytest.mark.parametrize(
    "given",
    ["postgres://u:p@db.internal:5432/app", "postgresql://u:p@db.internal:5432/app"],
)
def test_platform_database_urls_get_the_async_driver(given: str) -> None:
    assert Settings(database_url=given).database_url == "postgresql+asyncpg://u:p@db.internal:5432/app"


async def wait_for_status(client: AsyncClient, headers: dict, doc_id: str, status: str) -> None:
    for _ in range(200):
        if (await client.get(f"/documents/{doc_id}", headers=headers)).json()["status"] == status:
            return
        await asyncio.sleep(0.02)
    raise AssertionError(f"document never reached {status}")


async def test_worker_loop_indexes_in_the_background_and_survives_a_failing_round(
    client: AsyncClient, tenants: dict[str, TenantFixture], monkeypatch: pytest.MonkeyPatch
) -> None:
    real, calls = worker.run_once, []

    async def flaky() -> int:  # first round: the database is "restarting"
        calls.append(1)
        if len(calls) == 1:
            raise ConnectionError("db restarting")
        return await real()

    monkeypatch.setattr(worker, "run_once", flaky)
    stop = asyncio.Event()
    loop = asyncio.create_task(worker.run_forever(stop, 0.02))  # what EMBEDDED_WORKER=true starts in the lifespan
    try:
        h = tenants["acme"].member
        r = await client.post("/documents", headers=h, files={"file": ("travel.md", DOC, "text/markdown")})
        await wait_for_status(client, h, r.json()["document"]["id"], "indexed")
    finally:
        stop.set()
        await asyncio.wait_for(loop, 2)
    assert len(calls) >= 2  # the failure was logged and the loop went on


async def test_corpus_loader_restores_a_file_lost_before_indexing(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    h = tenants["acme"].member
    r = await client.post("/documents", headers=h, files={"file": ("travel.md", DOC, "text/markdown")})
    doc_id = r.json()["document"]["id"]
    storage = get_storage()
    async with db.SessionLocal() as s:  # type: ignore[misc]
        version = await s.scalar(select(DocumentVersion).where(DocumentVersion.document_id == doc_id))
        await storage.delete(version.object_key)  # the restart wiped the disk before the worker got to it…
        assert await worker.run_once() == 1
        await s.execute(update(IngestionJob).values(attempts=3))  # …and every retry failed: the job is dead
        await s.commit()
    async with db.SessionLocal() as s:  # type: ignore[misc]
        await worker.run_once()
        job = await s.scalar(select(IngestionJob))
        assert job.status in (JobStatus.FAILED, JobStatus.DEAD)

        assert await restore_if_lost(s, storage, version.document_id, DOC) == 1
        assert await storage.get(version.object_key) == DOC
        assert await restore_if_lost(s, storage, version.document_id, DOC) == 0  # idempotent
    assert await worker.run_once() == 1
    async with db.SessionLocal() as s:  # type: ignore[misc]
        assert (await s.get(Document, version.document_id)).status == DocumentStatus.INDEXED
        assert await restore_if_lost(s, storage, version.document_id, DOC) == 0  # indexed: nothing to restore


@pytest.mark.parametrize(("role", "serves"), [("init", False), ("all-in-one", True)])
def test_boot_runs_migrations_seed_and_upload_in_order_then_serves(monkeypatch, role: str, serves: bool) -> None:
    calls: list[str] = []

    async def fake_seed() -> None:
        calls.append("seed")

    async def fake_upload(wait: bool) -> None:
        calls.append(f"upload wait={wait}")

    monkeypatch.setattr(boot.command, "upgrade", lambda cfg, rev: calls.append(f"migrate {rev}"))
    monkeypatch.setattr(seed, "main", fake_seed)
    monkeypatch.setattr(ingest_corpus, "main", fake_upload)
    monkeypatch.setattr(boot, "serve", lambda: calls.append("serve"))

    boot.main([role])

    # upload must not wait for indexing: the worker (or the embedded worker) does that after the API is up
    assert calls == ["migrate head", "seed", "upload wait=False"] + (["serve"] if serves else [])
    with pytest.raises(SystemExit):
        boot.main(["api"])
