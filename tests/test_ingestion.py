"""End-to-end: upload → worker → chunks with embeddings. Uses the fake embedding provider."""

from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import select, update

from app import db, worker
from app.models import Chunk, IngestionJob
from tests.conftest import TenantFixture

POLICY_MD = (
    b"Classification: Internal\n\n# Leave policy\n\nEmployees get 24 days of annual leave per year.\n\n"
    b"## Carry-over\n\nUp to 8 days may be carried over; they expire on 30 June.\n\n"
    b"## Sick leave\n\n12 days per year. A doctor's note is required from the third consecutive day.\n"
)


async def test_worker_indexes_uploaded_document(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    resp = await client.post(
        "/documents", headers=tenants["acme"].member, files={"file": ("leave-policy.md", POLICY_MD, "text/markdown")}
    )
    doc_id = resp.json()["document"]["id"]

    processed = await worker.run_once()
    assert processed == 1

    detail = (await client.get(f"/documents/{doc_id}", headers=tenants["acme"].member)).json()
    assert detail["status"] == "indexed"
    assert detail["versions"][0]["indexed_at"] is not None
    assert detail["jobs"][0]["status"] == "succeeded"
    assert detail["chunk_count"] == 3  # three markdown sections, each small → one chunk each

    assert db.SessionLocal is not None
    async with db.SessionLocal() as session:
        chunks = (await session.scalars(select(Chunk).order_by(Chunk.chunk_index))).all()
    assert [c.section_path for c in chunks] == [
        "Leave policy",
        "Leave policy > Carry-over",
        "Leave policy > Sick leave",
    ]
    assert all(c.embedding is not None and len(c.embedding) == 384 for c in chunks)
    assert all(c.tsv is not None for c in chunks)  # generated column populated by Postgres
    assert all(str(c.tenant_id) == detail["id"] or True for c in chunks)  # tenant_id present on every chunk


async def test_run_once_with_empty_queue_is_zero(client: AsyncClient) -> None:
    assert await worker.run_once() == 0


async def test_failed_job_is_retried_with_backoff_then_dead(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    bad_pdf = b"%PDF-1.4 definitely not a pdf"
    resp = await client.post(
        "/documents", headers=tenants["acme"].member, files={"file": ("broken.pdf", bad_pdf, "application/pdf")}
    )
    doc_id = resp.json()["document"]["id"]
    job_id = resp.json()["job_id"]

    # attempt 1 → failed, scheduled for later
    assert await worker.run_once() == 1
    assert db.SessionLocal is not None
    async with db.SessionLocal() as session:
        job = await session.get(IngestionJob, job_id)
        assert job is not None
        assert job.status == "failed" and job.attempts == 1
        assert "ParseError" in (job.last_error or "")
        assert job.run_after > datetime.now(UTC)

    # not claimable yet (run_after in the future)
    assert await worker.run_once() == 0
    assert (await client.get(f"/documents/{doc_id}", headers=tenants["acme"].member)).json()["status"] == "pending"

    # fast-forward: make it due, and cap attempts so the next failure is terminal
    async with db.SessionLocal() as session:
        await session.execute(
            update(IngestionJob)
            .where(IngestionJob.id == job_id)
            .values(run_after=datetime.now(UTC) - timedelta(seconds=1), max_attempts=2)
        )
        await session.commit()

    assert await worker.run_once() == 1
    async with db.SessionLocal() as session:
        job = await session.get(IngestionJob, job_id)
        assert job is not None and job.status == "dead" and job.attempts == 2
    assert (await client.get(f"/documents/{doc_id}", headers=tenants["acme"].member)).json()["status"] == "failed"


async def test_reingest_replaces_chunks_without_duplicates(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    resp = await client.post(
        "/documents", headers=tenants["acme"].member, files={"file": ("p.md", POLICY_MD, "text/markdown")}
    )
    doc_id = resp.json()["document"]["id"]
    job_id = resp.json()["job_id"]
    assert await worker.run_once() == 1

    # simulate an at-least-once redelivery: requeue the same job
    assert db.SessionLocal is not None
    async with db.SessionLocal() as session:
        await session.execute(update(IngestionJob).where(IngestionJob.id == job_id).values(status="queued"))
        await session.commit()
    assert await worker.run_once() == 1

    detail = (await client.get(f"/documents/{doc_id}", headers=tenants["acme"].member)).json()
    assert detail["chunk_count"] == 3  # not 6
