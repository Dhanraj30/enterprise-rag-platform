"""FastAPI application entry point."""

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import cache, db, observability, tracing, worker
from app.config import Settings, get_settings
from app.embeddings import get_embedding_provider
from app.rerank import get_reranker
from app.routers import admin, ask, demo, documents, health, search

log = logging.getLogger(__name__)


def warm_models(settings: Settings) -> None:
    """Load the ONNX models and run one inference each before serving. Found with tracing (note 12): without this the
    first question in a new process paid ~180 ms of model loading in a gap no span covered, and corroboration paid
    the cross-encoder's load. After a deploy or a scale-out, that is every new replica's first users."""
    t = time.perf_counter()
    get_embedding_provider().embed_query("warm up")
    # corroboration scores sentences with it; multi-part questions rerank with it
    if settings.rerank_enabled or settings.corroboration_enabled or settings.multi_part_rerank:
        get_reranker().score("warm up", ["warm up"])
    log.info("models ready", extra={"ms": round((time.perf_counter() - t) * 1000, 1)})


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Runs once at startup (before the yield) and once at shutdown (after it)."""
    settings = get_settings()
    observability.configure_logging(settings.log_level, json_logs=settings.json_logs)
    tracing.configure(
        settings.tracing, service_name=settings.otel_service_name, endpoint=settings.otel_exporter_otlp_endpoint
    )
    await db.init_engine(settings.database_url)
    tracing.instrument_engine(db.engine)
    await cache.init_redis(settings.redis_url)
    await asyncio.to_thread(warm_models, settings)
    stop, embedded = asyncio.Event(), None
    if settings.embedded_worker:
        embedded = asyncio.create_task(worker.run_forever(stop, settings.worker_poll_seconds), name="embedded-worker")
        log.info("embedded worker started")
    yield
    if embedded is not None:
        stop.set()
        await embedded  # finishes the job in hand: jobs are idempotent, but a clean stop avoids a lease wait
    await cache.close_redis()
    await db.dispose_engine()
    tracing.shutdown()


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
