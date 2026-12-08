"""Background worker: claims ingestion jobs from Postgres and runs the pipeline.

Why Postgres as the queue (and not Redis/Celery yet): the job row and the data it produces live in the same
database, so claiming, finishing and failing a job are ordinary transactions. The trick that makes it safe
with many workers is `FOR UPDATE SKIP LOCKED`: each worker locks the row it claims and the others skip past
it instead of blocking, so two workers can never take the same job.

Delivery semantics: at-least-once. If a worker crashes mid-job the row stays `processing`; a reaper (M7) will
requeue stale ones. The pipeline is idempotent (it replaces a version's chunks), so a re-run is harmless.

Retries: exponential backoff via `run_after`; after `max_attempts` the job is `dead` and the document `failed`.

    uv run python -m app.worker            # loop forever
    await run_once()                       # drain the queue once (tests, scripts)
"""

import asyncio
import logging
import signal
from datetime import UTC, datetime, timedelta
from uuid import UUID

from opentelemetry import trace
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app import db, tracing
from app.config import get_settings
from app.deps import get_storage
from app.embeddings import get_embedding_provider
from app.ingestion.pipeline import ingest_version
from app.models import Document, DocumentStatus, DocumentVersion, IngestionJob, JobStatus

log = logging.getLogger("worker")

BASE_BACKOFF_SECONDS = 5


def backoff(attempt: int) -> timedelta:
    """5s, 10s, 20s, 40s ... capped at 1h."""
    return timedelta(seconds=min(BASE_BACKOFF_SECONDS * 2 ** (attempt - 1), 3600))


CLAIM_SQL = text(
    """
    UPDATE ingestion_jobs
       SET status = 'processing', attempts = attempts + 1, started_at = now(), updated_at = now()
     WHERE id = (
           SELECT id FROM ingestion_jobs
            WHERE status IN ('queued', 'failed') AND run_after <= now()
            ORDER BY created_at
            FOR UPDATE SKIP LOCKED
            LIMIT 1
     )
    RETURNING id
    """
)


async def claim_job(session: AsyncSession) -> UUID | None:
    job_id = await session.scalar(CLAIM_SQL)
    await session.commit()  # release the row lock immediately; the claim itself is the lease
    return job_id


async def process_job(session: AsyncSession, job_id: UUID) -> None:
    job = await session.get(IngestionJob, job_id)
    assert job is not None
    # Each job is the root of its own trace (CONSUMER span), linked to the upload request that queued it.
    with tracing.tracer.start_as_current_span(
        "ingest.job",
        kind=trace.SpanKind.CONSUMER,
        links=tracing.link_to(job.traceparent),
        attributes={"job.id": str(job.id), "job.attempt": job.attempts, "tenant": str(job.tenant_id)},
    ) as span:
        await _process_job(session, job, span)


async def _process_job(session: AsyncSession, job: IngestionJob, span: trace.Span) -> None:
    job_id = job.id
    version = await session.get(DocumentVersion, job.document_version_id)
    assert version is not None
    document = await session.get(Document, version.document_id)
    assert document is not None

    document.status = DocumentStatus.PROCESSING
    await session.commit()
    # Plain values, captured now: after a rollback every ORM object is expired, and touching an attribute
    # would trigger a lazy load, which async SQLAlchemy cannot do implicitly (MissingGreenlet).
    version_id, document_id = version.id, document.id

    try:
        n = await ingest_version(session, get_storage(), get_embedding_provider(), version_id)
    except Exception as e:
        await session.rollback()
        job = await session.get(IngestionJob, job_id)
        document = await session.get(Document, document_id)
        assert job is not None and document is not None
        job.last_error = f"{type(e).__name__}: {e}"[:2000]
        job.finished_at = datetime.now(UTC)
        tracing.record_error(e)
        if job.attempts >= job.max_attempts:
            job.status = JobStatus.DEAD
            document.status = DocumentStatus.FAILED
            log.error("job %s dead after %d attempts: %s", job.id, job.attempts, job.last_error)
        else:
            job.status = JobStatus.FAILED
            job.run_after = datetime.now(UTC) + backoff(job.attempts)
            document.status = DocumentStatus.PENDING
            log.warning("job %s failed (attempt %d), retry at %s: %s", job.id, job.attempts, job.run_after, e)
        span.set_attribute("job.outcome", job.status.value)
        await session.commit()
        return

    job.status = JobStatus.SUCCEEDED
    job.finished_at = datetime.now(UTC)
    span.set_attributes({"job.outcome": "succeeded", "chunks": n})
    await session.commit()
    log.info("job %s succeeded: %d chunks", job.id, n)


REQUEUE_STALE_SQL = text(
    """
    UPDATE ingestion_jobs
       SET status = 'queued', last_error = 'lease expired: worker did not finish within :lease seconds',
           updated_at = now()
     WHERE status = 'processing' AND started_at < now() - make_interval(secs => :lease)
    RETURNING id
    """
)


async def requeue_stale_jobs(session: AsyncSession, lease_seconds: int) -> int:
    """Reaper: a worker that died mid-job leaves its row 'processing' forever. Any such row older than the lease
    is handed back to the queue. Safe because the pipeline is idempotent. `attempts` was already incremented at
    claim time, so a job that keeps killing workers still dies after max_attempts."""
    ids = (await session.scalars(REQUEUE_STALE_SQL, {"lease": lease_seconds})).all()
    await session.commit()
    if ids:
        log.warning("requeued %d stale job(s): %s", len(ids), ", ".join(str(i) for i in ids[:5]))
    return len(ids)


async def run_once() -> int:
    """Requeue stale jobs, then claim and process jobs until none are claimable. Returns how many were processed."""
    assert db.SessionLocal is not None, "init_engine() first"
    async with db.SessionLocal() as session:
        await requeue_stale_jobs(session, get_settings().job_lease_seconds)
    processed = 0
    while True:
        async with db.SessionLocal() as session:
            job_id = await claim_job(session)
            if job_id is None:
                return processed
            await process_job(session, job_id)
            processed += 1


async def pending_count() -> int:
    assert db.SessionLocal is not None
    async with db.SessionLocal() as session:
        return (
            await session.scalar(
                select(text("count(*)")).select_from(IngestionJob).where(IngestionJob.status == JobStatus.QUEUED)
            )
            or 0
        )


async def run_forever(stop: asyncio.Event, poll_seconds: float) -> None:
    """Drain the queue, sleep, repeat, until `stop` is set. Used by `main()` and by the API's embedded worker.
    A failing round (database restarting) is logged and retried after the poll interval, never fatal."""
    while not stop.is_set():
        try:
            n = await run_once()
        except Exception:
            log.exception("worker round failed; retrying in %.1fs", poll_seconds)
            n = 0
        if n == 0:
            try:
                await asyncio.wait_for(stop.wait(), timeout=poll_seconds)
            except TimeoutError:
                pass


async def main() -> None:
    settings = get_settings()
    from app.observability import configure_logging

    configure_logging(settings.log_level, json_logs=settings.json_logs)
    tracing.configure(settings.tracing, service_name="contextiq-worker", endpoint=settings.otel_exporter_otlp_endpoint)
    await db.init_engine(settings.database_url)
    tracing.instrument_engine(db.engine)
    from app import cache

    await cache.init_redis(settings.redis_url)  # the worker bumps corpus versions after indexing
    get_embedding_provider()  # load the model once, up front, so the first job doesn't pay for it
    log.info("worker started; polling every %.1fs", settings.worker_poll_seconds)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    try:
        await run_forever(stop, settings.worker_poll_seconds)
    finally:
        await db.dispose_engine()
        tracing.shutdown()  # flush queued spans before the process exits
        log.info("worker stopped")


if __name__ == "__main__":
    asyncio.run(main())
