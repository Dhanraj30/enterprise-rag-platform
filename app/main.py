"""FastAPI application entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import cache, db, observability
from app.config import get_settings
from app.routers import admin, ask, demo, documents, health, search


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Runs once at startup (before the yield) and once at shutdown (after it)."""
    settings = get_settings()
    observability.configure_logging(settings.log_level, json_logs=settings.json_logs)
    await db.init_engine(settings.database_url)
    await cache.init_redis(settings.redis_url)
    yield
    await cache.close_redis()
    await db.dispose_engine()


app = FastAPI(
    title="ContextIQ",
    version="0.4.0",
    lifespan=lifespan,
    # OpenAPI/docs stay on in dev; production deployments can hide them via a reverse proxy or set these to None.
)
observability.install(app)
app.include_router(health.router)
app.include_router(documents.router)
app.include_router(search.router)
app.include_router(ask.router)
app.include_router(admin.router)
app.include_router(demo.router)
