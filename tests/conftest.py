"""Shared pytest fixtures.

Tests talk to a real Postgres (the one from docker-compose, or the CI service container),
so DATABASE_URL must be set. That is deliberate: pgvector behaviour cannot be faked with SQLite.

Strategy:
- once per test session: `alembic upgrade head` so the schema matches the migrations exactly
- per test: TRUNCATE every table, so tests never depend on each other's data
- embeddings/reranker use the deterministic "fake" providers (no model download, milliseconds)
"""

import os
import tempfile
from collections.abc import AsyncIterator
from dataclasses import dataclass

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

# Environment must be set before app.config is imported (Settings is cached on first use).
#
# Tests get their OWN database: every test truncates all tables, which would destroy the seeded demo data if it ran
# against the dev DB (it did, once). We take DATABASE_URL (dev or CI), append "_test" to the database name, and
# create that database if it does not exist yet.
_BASE_URL = os.environ.get("DATABASE_URL", "postgresql+asyncpg://contextiq:contextiq@localhost:5432/contextiq")
_ADMIN_URL, _, _DB_NAME = _BASE_URL.rpartition("/")
TEST_DB_NAME = _DB_NAME if _DB_NAME.endswith("_test") else f"{_DB_NAME}_test"
os.environ["DATABASE_URL"] = f"{_ADMIN_URL}/{TEST_DB_NAME}"
os.environ["EMBEDDING_PROVIDER"] = "fake"
os.environ["RERANKER_PROVIDER"] = "fake"
os.environ["LLM_PROVIDER"] = "fake"
os.environ["REDIS_URL"] = "fake://"  # in-memory fakeredis: real Redis semantics incl. Lua, no container needed
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="contextiq-test-")

from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from app import db  # noqa: E402
from app.auth import generate_api_key, hash_api_key  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ApiKey, Base, Role, Tenant  # noqa: E402


async def _ensure_test_database() -> None:
    # CREATE DATABASE cannot run inside a transaction → AUTOCOMMIT isolation level.
    engine = create_async_engine(f"{_ADMIN_URL}/postgres", isolation_level="AUTOCOMMIT")
    async with engine.connect() as conn:
        exists = await conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": TEST_DB_NAME})
        if not exists:
            await conn.execute(text(f'CREATE DATABASE "{TEST_DB_NAME}"'))
    await engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def migrate_database() -> None:
    import asyncio

    asyncio.run(_ensure_test_database())
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    """An HTTP client that calls the app in-process, with lifespan (startup/shutdown) running.
    Truncates all tables after the test."""
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as c:
            yield c
        from app import cache

        if cache.client() is not None:
            await cache.client().flushall()
        assert db.engine is not None
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        async with db.engine.begin() as conn:
            await conn.execute(text(f"TRUNCATE {tables} CASCADE"))


@dataclass
class TenantFixture:
    slug: str
    member: dict[str, str]  # headers for a MEMBER key
    hr_admin: dict[str, str]  # headers for an HR_ADMIN key


@pytest.fixture
async def tenants(client: AsyncClient) -> dict[str, TenantFixture]:
    """Two tenants (acme, orbit), each with a member key and an hr_admin key. Returns ready-to-use headers."""
    assert db.SessionLocal is not None
    out: dict[str, TenantFixture] = {}
    async with db.SessionLocal() as session:
        for slug in ("acme", "orbit"):
            tenant = Tenant(slug=slug, name=slug.title())
            session.add(tenant)
            await session.flush()
            keys: dict[str, dict[str, str]] = {}
            for role in (Role.MEMBER, Role.HR_ADMIN):
                plaintext = generate_api_key()
                session.add(ApiKey(tenant_id=tenant.id, key_hash=hash_api_key(plaintext), role=role, label=role))
                keys[role] = {"X-API-Key": plaintext}
            out[slug] = TenantFixture(slug=slug, member=keys[Role.MEMBER], hr_admin=keys[Role.HR_ADMIN])
        await session.commit()
    return out
