"""Liveness and readiness.

/health  — liveness: the process is up and can reach the DB (cheap; load balancers poll it every few seconds).
/ready   — readiness: everything this instance needs to serve correctly:
           DB reachable · pgvector installed · schema at the latest migration · LLM provider configured ·
           plus queue depth and oldest queued job age as operational signals.
           Returns 503 if any hard check fails, so an orchestrator (ECS/K8s) stops routing traffic to it.
"""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Response, status
from sqlalchemy import text

from app import cache
from app.config import get_settings
from app.deps import DbSession
from app.llm import LLMNotConfigured, build_provider

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(session: DbSession) -> dict:
    await session.execute(text("SELECT 1"))
    result = await session.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
    return {"status": "ok", "db": "ok", "pgvector": result.scalar_one_or_none()}


def _expected_migration_head() -> str | None:
    ini = Path(__file__).resolve().parents[2] / "alembic.ini"
    if not ini.exists():
        return None
    return ScriptDirectory.from_config(Config(str(ini))).get_current_head()


@router.get("/ready")
async def ready(session: DbSession, response: Response) -> dict:
    checks: dict[str, dict] = {}
    ok = True

    try:
        pgv = (await session.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))).scalar()
        checks["database"] = {"ok": True, "pgvector": pgv}
        if not pgv:
            checks["database"] = {"ok": False, "error": "pgvector extension missing"}
            ok = False
    except Exception as e:
        checks["database"] = {"ok": False, "error": type(e).__name__}
        ok = False

    try:
        current = (await session.execute(text("SELECT version_num FROM alembic_version"))).scalar()
        expected = _expected_migration_head()
        up_to_date = expected is None or current == expected
        checks["migrations"] = {"ok": up_to_date, "current": current, "expected": expected}
        ok &= up_to_date
    except Exception as e:
        checks["migrations"] = {"ok": False, "error": type(e).__name__}
        ok = False

    try:
        provider = build_provider(get_settings())
        checks["llm"] = {"ok": True, "provider": provider.name, "model": provider.model}
    except LLMNotConfigured as e:
        checks["llm"] = {"ok": False, "error": str(e)}
        ok = False

    try:
        row = (
            await session.execute(
                text(
                    "SELECT count(*) FILTER (WHERE status='queued') AS queued,"
                    "       count(*) FILTER (WHERE status='processing') AS processing,"
                    "       count(*) FILTER (WHERE status='dead') AS dead,"
                    "       EXTRACT(EPOCH FROM now() - min(created_at) FILTER (WHERE status='queued'))"
                    "         AS oldest_queued_s"
                    "  FROM ingestion_jobs"
                )
            )
        ).one()
        checks["queue"] = {
            "ok": True,
            "queued": row.queued,
            "processing": row.processing,
            "dead": row.dead,
            "oldest_queued_seconds": round(float(row.oldest_queued_s), 1) if row.oldest_queued_s is not None else None,
        }
    except Exception as e:
        checks["queue"] = {"ok": False, "error": type(e).__name__}

    # Redis is an accelerator (fail open): its absence degrades, it does not make the instance unready.
    redis_ok, redis_err = await cache.ping()
    checks["redis"] = {
        "ok": redis_ok,
        "status": "ok" if redis_ok else "degraded",
        **({"error": redis_err} if redis_err else {}),
    }

    if not ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "ready" if ok else "not_ready", "checks": checks}
