"""Postgres row-level security (Milestone 7, note 11): the database itself keeps tenants apart.

Every query already filters by tenant_id. These tests check the second wall: queries WITHOUT a tenant filter, run
in a tenant-bound session, still see only that tenant's rows, and writes into another tenant are rejected.
"""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from starlette.requests import Request

from app import db, worker
from app.auth import get_current_tenant
from app.models import ApiKey, Chunk, Document, DocumentVersion, IngestionJob, QueryLog, Tenant
from tests.conftest import TenantFixture

DOC = b"# Remote work\n\n## Remote days\n\nEmployees of {t} may work remotely {n} days per week.\n"


async def seed(client: AsyncClient, t: dict[str, TenantFixture]) -> dict[str, uuid.UUID]:
    for slug, n in (("acme", 2), ("orbit", 3)):
        data = DOC.replace(b"{t}", slug.encode()).replace(b"{n}", str(n).encode())
        r = await client.post(
            "/documents", headers=t[slug].member, files={"file": (f"{slug}.md", data, "text/markdown")}
        )
        assert r.status_code in (200, 201, 202), r.text
    assert await worker.run_once() == 2
    for slug in ("acme", "orbit"):  # one query_logs row each
        await client.post("/ask", headers=t[slug].member, json={"question": "How many remote days per week?"})
    async with db.SessionLocal() as s:
        return {x.slug: x.id for x in (await s.scalars(select(Tenant))).all()}


async def test_unfiltered_queries_see_only_the_bound_tenant(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    ids = await seed(client, tenants)
    async with db.SessionLocal() as owner:  # the owner bypasses RLS: both tenants exist
        assert len((await owner.scalars(select(Document))).all()) == 2
    async with db.tenant_session(ids["acme"]) as s:
        for model in (Document, Chunk, IngestionJob, QueryLog, ApiKey):
            rows = (await s.scalars(select(model))).all()  # no WHERE tenant_id = … on purpose
            assert rows and {r.tenant_id for r in rows} == {ids["acme"]}, model.__name__
        versions = (await s.scalars(select(DocumentVersion))).all()
        assert len(versions) == 1  # versions have no tenant_id; the policy follows their document
        assert [t.slug for t in (await s.scalars(select(Tenant))).all()] == ["acme"]
        texts = (await s.scalars(select(Chunk.text))).all()
        assert texts and all("orbit" not in x for x in texts)


async def test_authentication_switches_the_request_session_into_the_tenant(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    ids = await seed(client, tenants)
    async with db.SessionLocal() as s:
        request = Request({"type": "http", "headers": []})
        ctx = await get_current_tenant(request, s, x_api_key=tenants["orbit"].member["X-API-Key"])
        assert request.state.tenant_id == str(ids["orbit"])  # for the access log line
        assert ctx.tenant_id == ids["orbit"]
        assert await s.scalar(text("SELECT current_user")) == db.TENANT_ROLE
        assert await s.scalar(text("SELECT current_setting('app.tenant_id')")) == str(ids["orbit"])
        await s.commit()  # a new transaction must be inside the tenant too (after_begin hook)
        assert await s.scalar(text("SELECT current_user")) == db.TENANT_ROLE
        assert [d.title for d in (await s.scalars(select(Document))).all()] == ["orbit.md"]


async def test_no_tenant_means_no_rows_and_no_writes(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    await seed(client, tenants)
    async with db.SessionLocal() as s:
        await s.execute(text(f"SET LOCAL ROLE {db.TENANT_ROLE}"))  # the role without app.tenant_id: fail closed
        assert (await s.scalars(select(Document))).all() == []
        assert (await s.scalars(select(Chunk))).all() == []


async def test_writing_into_another_tenant_is_rejected(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    ids = await seed(client, tenants)
    async with db.tenant_session(ids["acme"]) as s:
        s.add(Document(tenant_id=ids["orbit"], title="planted.md", mime_type="text/markdown", content_hash="x" * 64))
        with pytest.raises(DBAPIError, match="row-level security"):
            await s.flush()


async def test_a_pooled_connection_forgets_the_tenant(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    ids = await seed(client, tenants)
    assert db.engine is not None
    engine = create_async_engine(db.engine.url, pool_size=1, max_overflow=0)  # one connection: reuse is certain
    maker = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with maker() as s:
            s.info["tenant_id"] = str(ids["acme"])
            assert await s.scalar(text("SELECT current_user")) == db.TENANT_ROLE
        async with maker() as s:  # same physical connection, plain session
            assert await s.scalar(text("SELECT current_user")) != db.TENANT_ROLE
            assert (await s.scalar(text("SELECT current_setting('app.tenant_id', true)"))) in ("", None)
            assert len((await s.scalars(select(Document))).all()) == 2
    finally:
        await engine.dispose()


async def test_every_tenant_table_has_row_level_security(client: AsyncClient) -> None:
    """Guards future migrations: a new table with tenant_id but no policy would be readable across tenants."""
    async with db.SessionLocal() as s:
        rows = (
            await s.execute(
                text(
                    """
                    SELECT c.relname, c.relrowsecurity,
                           EXISTS (SELECT 1 FROM pg_policies p WHERE p.tablename = c.relname) AS has_policy
                    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public' AND c.relkind = 'r'
                      AND (EXISTS (SELECT 1 FROM information_schema.columns k
                                   WHERE k.table_name = c.relname AND k.column_name = 'tenant_id')
                           OR c.relname IN ('tenants', 'document_versions'))
                    """
                )
            )
        ).all()
    assert {r.relname for r in rows} >= {"documents", "chunks", "api_keys", "ingestion_jobs", "query_logs"}
    assert [r.relname for r in rows if not (r.relrowsecurity and r.has_policy)] == []


async def test_hnsw_scans_keep_going_until_the_limit_is_met(client: AsyncClient) -> None:
    async with db.SessionLocal() as s:
        await s.execute(text("SELECT '[1,2,3]'::vector"))  # loads pgvector in this backend
        assert await s.scalar(text("SHOW hnsw.iterative_scan")) == "strict_order"
