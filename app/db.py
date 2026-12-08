"""Database access: one async engine (connection pool) per process, one session per request.

Lifecycle:
    startup  -> init_engine(url)      (called from the FastAPI lifespan)
    request  -> get_session()         (injected into routes with Depends)
    shutdown -> dispose_engine()

Row-level security (note 11, migration a4e120400221): once auth knows the tenant, `bind_tenant()` marks the session,
and every transaction it starts switches to the `ciq_tenant` role with `app.tenant_id` set — both transaction-local,
so a pooled connection never carries a tenant into the next request. Postgres then filters every table by tenant
even if a query forgets `WHERE tenant_id = …`. Unbound sessions (worker, scripts, /health) run as the owner.
"""

from collections.abc import AsyncIterator
from uuid import UUID

from sqlalchemy import event, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, SessionTransaction

# Module-level state, set once by init_engine(). "None" until startup has run.
engine: AsyncEngine | None = None
SessionLocal: async_sessionmaker[AsyncSession] | None = None


def _server_settings() -> dict[str, str]:
    from app.config import get_settings

    scan = get_settings().hnsw_iterative_scan
    return {"hnsw.iterative_scan": scan} if scan else {}


async def init_engine(url: str) -> None:
    """Create the connection pool. Schema (including the pgvector extension) is owned by Alembic migrations."""
    global engine, SessionLocal

    engine = create_async_engine(
        url,
        # Before handing out a pooled connection, send a cheap "ping". If Postgres restarted
        # (or a firewall dropped the idle socket), the stale connection is replaced instead
        # of the request failing with "connection reset".
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        # pgvector ≥ 0.8: keep walking the HNSW graph until LIMIT rows pass the WHERE filters. Without it an index scan
        # returns ~ef_search (40) nearest chunks of ALL tenants and the tenant filter throws most away: measured 23 of
        # 40 requested candidates (note 11). Set per connection, so every session — API, worker, eval scripts — gets it.
        connect_args={"server_settings": _server_settings()},
    )

    # expire_on_commit=False: after commit, objects keep their loaded attributes instead of
    # being re-fetched lazily. Lazy loads are implicit I/O, which async code cannot do.
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def dispose_engine() -> None:
    """Close every pooled connection. Called once at shutdown."""
    global engine, SessionLocal
    if engine is not None:
        await engine.dispose()
    engine = None
    SessionLocal = None


TENANT_ROLE = "ciq_tenant"
# plan_cache_mode: asyncpg uses prepared statements, and after 5 runs Postgres may switch to a cached *generic* plan.
# Under RLS that plan cannot fold the policy into a one-time check: keyword search p50 2.0 → 5.7 ms (note 11).
# Custom plans cost a little planning per query and win back the whole difference.
_ENTER_TENANT = text(
    "SELECT set_config('role', :role, true), set_config('app.tenant_id', :tenant, true), "
    "set_config('plan_cache_mode', 'force_custom_plan', true)"
)


@event.listens_for(Session, "after_begin")
def _enter_tenant(session: Session, transaction: SessionTransaction, connection: Connection) -> None:
    """Every transaction of a tenant-bound session runs as the tenant role (one extra round trip per transaction).

    A sync-Session event: AsyncSession wraps a sync Session, and SQL executed here runs on the same connection."""
    tenant = session.info.get("tenant_id")
    if tenant:
        connection.execute(_ENTER_TENANT, {"role": TENANT_ROLE, "tenant": tenant})


async def bind_tenant(session: AsyncSession, tenant_id: UUID) -> None:
    """From now on this session works inside one tenant. Applies to the current transaction too (auth already ran
    its API-key lookup, which has to see all tenants' keys, so the transaction is open)."""
    session.info["tenant_id"] = str(tenant_id)
    if session.in_transaction():
        await session.execute(_ENTER_TENANT, {"role": TENANT_ROLE, "tenant": str(tenant_id)})


def tenant_session(tenant_id: UUID) -> AsyncSession:
    """A new session bound to one tenant, for work outside the request's own session (e.g. after streaming)."""
    if SessionLocal is None:
        raise RuntimeError("Database not initialised: init_engine() has not run")
    session = SessionLocal()
    session.info["tenant_id"] = str(tenant_id)
    return session


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request.

    Code before `yield` runs when the request starts; the `async with` block closes the
    session (returning the connection to the pool) after the response has been sent.
    """
    if SessionLocal is None:
        raise RuntimeError("Database not initialised: init_engine() has not run")
    async with SessionLocal() as session:
        yield session
