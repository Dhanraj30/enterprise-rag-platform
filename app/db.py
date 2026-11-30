"""Database access: one async engine (connection pool) per process, one session per request.

Lifecycle:
    startup  -> init_engine(url)      (called from the FastAPI lifespan)
    request  -> get_session()         (injected into routes with Depends)
    shutdown -> dispose_engine()
"""

from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

# Module-level state, set once by init_engine(). "None" until startup has run.
engine: AsyncEngine | None = None
SessionLocal: async_sessionmaker[AsyncSession] | None = None


async def init_engine(url: str) -> None:
    """Create the connection pool and make sure the pgvector extension exists."""
    global engine, SessionLocal

    engine = create_async_engine(
        url,
        # Before handing out a pooled connection, send a cheap "ping". If Postgres restarted
        # (or a firewall dropped the idle socket), the stale connection is replaced instead
        # of the request failing with "connection reset".
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
    )

    # expire_on_commit=False: after commit, objects keep their loaded attributes instead of
    # being re-fetched lazily. Lazy loads are implicit I/O, which async code cannot do.
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

    # engine.begin() = connection + transaction, committed when the block exits cleanly.
    # Idempotent, so it is safe to run on every startup (local, CI, prod).
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))


async def dispose_engine() -> None:
    """Close every pooled connection. Called once at shutdown."""
    global engine, SessionLocal
    if engine is not None:
        await engine.dispose()
    engine = None
    SessionLocal = None


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request.

    Code before `yield` runs when the request starts; the `async with` block closes the
    session (returning the connection to the pool) after the response has been sent.
    """
    if SessionLocal is None:
        raise RuntimeError("Database not initialised: init_engine() has not run")
    async with SessionLocal() as session:
        yield session
