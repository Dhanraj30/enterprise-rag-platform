"""Production-hardening behaviour: request ids, readiness, rate limits, document versioning, stale-job reaper, admin."""

import logging
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update

from app import db, worker
from app.models import Chunk, DocumentVersion, IngestionJob, JobStatus, Tenant
from app.ratelimit import limiters
from tests.conftest import TenantFixture

V1 = b"Classification: Internal\n\n# Remote work\n\nUp to 2 days per week remote.\n"
V2 = b"Classification: Internal\n\n# Remote work\n\nUp to 3 days per week remote. Supersedes v1.\n"


async def upload(client: AsyncClient, headers: dict[str, str], name: str, data: bytes) -> dict:
    r = await client.post("/documents", headers=headers, files={"file": (name, data, "text/markdown")})
    assert r.status_code in (200, 201), r.text
    return r.json()


async def search_titles_texts(client: AsyncClient, headers: dict[str, str], q: str) -> list[str]:
    r = await client.post(
        "/search", headers=headers, json={"query": q, "mode": "keyword", "top_k": 20, "rerank": False}
    )
    return [h["text"] for h in r.json()["hits"]]


# --- observability ---------------------------------------------------------------------------------


async def test_every_response_carries_a_request_id_and_security_headers(client: AsyncClient) -> None:
    r = await client.get("/health")
    assert r.headers["x-request-id"]
    assert r.headers["x-content-type-options"] == "nosniff"
    r2 = await client.get("/health", headers={"X-Request-ID": "trace-abc-123"})
    assert r2.headers["x-request-id"] == "trace-abc-123"  # client-supplied id is echoed, so logs correlate


async def test_access_log_names_the_tenant_of_the_verified_key(
    client: AsyncClient, tenants: dict[str, TenantFixture], caplog: pytest.LogCaptureFixture
) -> None:
    # The endpoint runs in a child task of the middleware (BaseHTTPMiddleware), so a contextvar set during auth was
    # invisible to the access log line: every line said tenant "-" until note 12. Auth now leaves it on request.state.
    async with db.SessionLocal() as s:  # type: ignore[misc]
        acme = await s.scalar(select(Tenant.id).where(Tenant.slug == "acme"))
    with caplog.at_level(logging.INFO, logger="access"):
        await client.get("/documents", headers=tenants["acme"].member)
        await client.get("/health")
    lines = [r for r in caplog.records if r.name == "access"]
    assert [r.tenant for r in lines] == [str(acme), "-"]  # no key, no tenant


async def test_ready_reports_checks(client: AsyncClient) -> None:
    r = await client.get("/ready")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ready"
    assert body["checks"]["database"]["ok"] and body["checks"]["migrations"]["ok"]
    assert body["checks"]["migrations"]["current"] == body["checks"]["migrations"]["expected"]
    assert body["checks"]["llm"] == {"ok": True, "provider": "fake", "model": "fake-1"}
    assert "queued" in body["checks"]["queue"]


# --- rate limiting -----------------------------------------------------------------------------------


async def test_ask_rate_limit_returns_429_with_retry_after(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    general, ask = limiters()
    await general.reset()
    await ask.reset()
    ask.rate_per_minute, old_burst = 3, ask.burst
    ask.burst = 3
    try:
        codes = []
        for _ in range(5):
            r = await client.post("/ask", headers=tenants["acme"].member, json={"question": "anything"})
            codes.append(r.status_code)
        assert codes[:3] == [200, 200, 200] and codes[3] == 429 and codes[4] == 429
        assert int(r.headers["retry-after"]) >= 1
        # another key is unaffected
        r2 = await client.post("/ask", headers=tenants["orbit"].member, json={"question": "anything"})
        assert r2.status_code == 200
    finally:
        ask.rate_per_minute, ask.burst = 20, old_burst
        await ask.reset()
        await general.reset()


# --- document versioning -----------------------------------------------------------------------------


async def test_new_version_replaces_old_chunks_atomically(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    h = tenants["acme"].member
    created = await upload(client, h, "remote-work.md", V1)
    doc_id = created["document"]["id"]
    assert await worker.run_once() == 1
    assert any("2 days" in t for t in await search_titles_texts(client, h, "remote days week"))

    r = await client.put(f"/documents/{doc_id}", headers=h, files={"file": ("remote-work.md", V2, "text/markdown")})
    assert r.status_code == 202, r.text
    assert r.json()["duplicate"] is False and r.json()["job_id"]
    # until the worker runs, the OLD version is still what's searchable (no gap)
    texts = await search_titles_texts(client, h, "remote days week")
    assert any("2 days" in t for t in texts) and not any("3 days" in t for t in texts)

    assert await worker.run_once() == 1
    texts = await search_titles_texts(client, h, "remote days week")
    assert any("3 days" in t for t in texts) and not any("2 days" in t for t in texts)

    detail = (await client.get(f"/documents/{doc_id}", headers=h)).json()
    assert detail["status"] == "indexed"
    assert [v["version"] for v in detail["versions"]] == [1, 2]
    assert detail["versions"][0]["valid_to"] is not None and detail["versions"][1]["valid_to"] is None
    assert detail["chunk_count"] == 1  # only v2's chunk remains

    assert db.SessionLocal is not None
    async with db.SessionLocal() as session:
        v1_id = detail["versions"][0]["id"]
        leftover = (await session.scalars(select(Chunk).where(Chunk.document_version_id == v1_id))).all()
        assert leftover == []


async def test_updating_with_same_bytes_is_a_noop(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    h = tenants["acme"].member
    doc_id = (await upload(client, h, "a.md", V1))["document"]["id"]
    r = await client.put(f"/documents/{doc_id}", headers=h, files={"file": ("a.md", V1, "text/markdown")})
    assert r.status_code == 200 and r.json()["duplicate"] is True and r.json()["job_id"] is None


async def test_updating_with_another_documents_bytes_is_a_conflict(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    h = tenants["acme"].member
    a = (await upload(client, h, "a.md", V1))["document"]["id"]
    await upload(client, h, "b.md", V2)
    r = await client.put(f"/documents/{a}", headers=h, files={"file": ("a.md", V2, "text/markdown")})
    assert r.status_code == 409


async def test_other_tenant_cannot_update(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    doc_id = (await upload(client, tenants["acme"].member, "a.md", V1))["document"]["id"]
    r = await client.put(
        f"/documents/{doc_id}", headers=tenants["orbit"].member, files={"file": ("a.md", V2, "text/markdown")}
    )
    assert r.status_code == 404


# --- stale-job reaper ---------------------------------------------------------------------------------


async def test_reaper_requeues_jobs_whose_worker_died(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    created = await upload(client, tenants["acme"].member, "a.md", V1)
    job_id = created["job_id"]
    assert db.SessionLocal is not None
    # simulate: a worker claimed it 2 hours ago and vanished
    async with db.SessionLocal() as session:
        await session.execute(
            update(IngestionJob)
            .where(IngestionJob.id == job_id)
            .values(status=JobStatus.PROCESSING, attempts=1, started_at=datetime.now(UTC) - timedelta(hours=2))
        )
        await session.commit()
    assert await worker.run_once() == 1  # reaper requeued it, then it was processed
    async with db.SessionLocal() as session:
        job = await session.get(IngestionJob, job_id)
        assert job is not None and job.status == JobStatus.SUCCEEDED and job.attempts == 2
        assert "lease expired" in (job.last_error or "")
    # a recent 'processing' job is left alone
    created2 = await upload(client, tenants["acme"].member, "b.md", V2)
    async with db.SessionLocal() as session:
        await session.execute(
            update(IngestionJob)
            .where(IngestionJob.id == created2["job_id"])
            .values(status=JobStatus.PROCESSING, started_at=datetime.now(UTC))
        )
        await session.commit()
    assert await worker.run_once() == 0


# --- admin ------------------------------------------------------------------------------------------------


async def test_admin_stats_requires_admin_role_and_is_tenant_scoped(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    assert (await client.get("/admin/stats", headers=tenants["acme"].member)).status_code == 403
    # promote acme's hr_admin key to admin for this test by creating an admin key directly
    from app.auth import generate_api_key, hash_api_key
    from app.models import ApiKey, Role, Tenant

    assert db.SessionLocal is not None
    async with db.SessionLocal() as session:
        acme = await session.scalar(select(Tenant).where(Tenant.slug == "acme"))
        assert acme is not None
        key = generate_api_key()
        session.add(ApiKey(tenant_id=acme.id, key_hash=hash_api_key(key), role=Role.ADMIN, label="admin"))
        await session.commit()
    admin = {"X-API-Key": key}

    await upload(client, tenants["acme"].member, "a.md", V1)
    await upload(client, tenants["orbit"].member, "o.md", V2)
    await worker.run_once()
    await client.post("/ask", headers=tenants["acme"].member, json={"question": "remote days"})

    r = await client.get("/admin/stats?hours=1", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["documents"] == {"indexed": 1}  # orbit's document is not counted
    assert body["ingestion_jobs"] == {"succeeded": 1}
    assert body["chunks"] == 1
    assert body["queries"]["count"] == 1 and body["queries"]["p95_ms"] is not None
    assert set(body["queries"]) >= {"abstain_rate", "cost_usd", "dropped_citations"}


async def test_versions_from_other_documents_do_not_leak_into_results(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    """Regression guard for the retire step: retiring versions of document A must not touch document B."""
    h = tenants["acme"].member
    a = (await upload(client, h, "a.md", V1))["document"]["id"]
    b = (await upload(client, h, "b.md", b"Classification: Internal\n\n# Other\n\nTelemetry every 5 seconds.\n"))[
        "document"
    ]["id"]
    assert await worker.run_once() == 2
    await client.put(f"/documents/{a}", headers=h, files={"file": ("a.md", V2, "text/markdown")})
    assert await worker.run_once() == 1
    assert db.SessionLocal is not None
    async with db.SessionLocal() as session:
        b_versions = (await session.scalars(select(DocumentVersion).where(DocumentVersion.document_id == b))).all()
        assert len(b_versions) == 1 and b_versions[0].valid_to is None
    assert any("5 seconds" in t for t in await search_titles_texts(client, h, "telemetry seconds"))
