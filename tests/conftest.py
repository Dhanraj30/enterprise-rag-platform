"""Shared pytest fixtures.

Tests talk to a real Postgres (the one from docker-compose, or the CI service container),
so DATABASE_URL must be set. That is deliberate: pgvector behaviour cannot be faked with SQLite.
"""

import os
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://contextiq:contextiq@localhost:5432/contextiq")

from app.main import app  # noqa: E402  (import after env is set)


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    """An HTTP client that calls the app in-process, with lifespan (startup/shutdown) running."""
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as c:
            yield c
