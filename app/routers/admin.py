"""Tenant admin endpoints: operational stats a tenant admin can see about their own workspace (spec §2 admin stories).

Everything is scoped to the caller's tenant; cross-tenant aggregation is deliberately not offered here.
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import text

from app import cache
from app.config import get_settings
from app.deps import CurrentTenant, DbSession
from app.models import Role

router = APIRouter(prefix="/admin", tags=["admin"])


def require_admin(tenant) -> None:
    if tenant.role != Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "admin role required")


@router.get("/stats")
async def stats(
    tenant: CurrentTenant,
    session: DbSession,
    hours: Annotated[int, Query(ge=1, le=24 * 30)] = 24,
) -> dict:
    require_admin(tenant)
    # asyncpg cannot infer a type for a bound timedelta inside `now() - :x`; pass an int and build the interval in SQL.
    p = {"t": tenant.tenant_id, "hours": hours}

    docs = (
        await session.execute(
            text("SELECT status, count(*) AS n FROM documents WHERE tenant_id = :t GROUP BY status"), p
        )
    ).all()
    jobs = (
        await session.execute(
            text("SELECT status, count(*) AS n FROM ingestion_jobs WHERE tenant_id = :t GROUP BY status"), p
        )
    ).all()
    chunks = (await session.execute(text("SELECT count(*) FROM chunks WHERE tenant_id = :t"), p)).scalar() or 0
    q = (
        await session.execute(
            text(
                """
                SELECT count(*)                                                  AS questions,
                       coalesce(avg(CASE WHEN abstained THEN 1 ELSE 0 END), 0)   AS abstain_rate,
                       coalesce(sum(input_tokens), 0)                            AS input_tokens,
                       coalesce(sum(output_tokens), 0)                           AS output_tokens,
                       coalesce(sum(cost_usd), 0)                                AS cost_usd,
                       percentile_cont(0.5) WITHIN GROUP (ORDER BY total_ms)     AS p50_ms,
                       percentile_cont(0.95) WITHIN GROUP (ORDER BY total_ms)    AS p95_ms,
                       percentile_cont(0.95) WITHIN GROUP (ORDER BY llm_ms)      AS llm_p95_ms,
                       coalesce(sum(dropped_citation_count), 0)                  AS dropped_citations,
                       coalesce(avg(CASE WHEN cache_hit THEN 1 ELSE 0 END), 0)   AS cache_hit_rate,
                       count(*) FILTER (WHERE conflict_count > 0)                AS answers_with_conflicts,
                       count(*) FILTER (WHERE flagged_evidence_count > 0)        AS answers_with_flagged_evidence,
                       coalesce(sum(removed_link_count), 0)                      AS removed_links
                  FROM query_logs
                 WHERE tenant_id = :t AND created_at >= now() - make_interval(hours => :hours)
                """
            ),
            p,
        )
    ).one()
    reasons = (
        await session.execute(
            text(
                "SELECT abstain_reason, count(*) AS n FROM query_logs "
                "WHERE tenant_id = :t AND abstained AND created_at >= now() - make_interval(hours => :hours) "
                "GROUP BY abstain_reason"
            ),
            p,
        )
    ).all()

    return {
        "window_hours": hours,
        "documents": {r.status: r.n for r in docs},
        "ingestion_jobs": {r.status: r.n for r in jobs},
        "chunks": chunks,
        "queries": {
            "count": q.questions,
            "abstain_rate": round(float(q.abstain_rate), 3),
            "abstain_reasons": {r.abstain_reason or "none": r.n for r in reasons},
            "input_tokens": int(q.input_tokens),
            "output_tokens": int(q.output_tokens),
            "cost_usd": round(float(q.cost_usd), 6),
            "p50_ms": round(float(q.p50_ms), 1) if q.p50_ms is not None else None,
            "p95_ms": round(float(q.p95_ms), 1) if q.p95_ms is not None else None,
            "llm_p95_ms": round(float(q.llm_p95_ms), 1) if q.llm_p95_ms is not None else None,
            "dropped_citations": int(q.dropped_citations),
            "cache_hit_rate": round(float(q.cache_hit_rate), 3),
            # answers where the documents disagreed: each one points at documentation someone should reconcile
            "answers_with_conflicts": int(q.answers_with_conflicts),
            # prompt-injection monitoring (note 10): a document trying to instruct the model is a security event —
            # find it via query_logs and the trace, then fix or remove the document
            "answers_with_flagged_evidence": int(q.answers_with_flagged_evidence),
            "removed_links": int(q.removed_links),
        },
        "llm_budget_today": {
            "tokens_used": await cache.tokens_used_today(tenant.tenant_id),
            "daily_limit": get_settings().tenant_daily_token_budget or None,
        },
    }
