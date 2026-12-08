"""What row-level security costs on the retrieval path (Milestone 7, note 11).

    uv run python -m scripts.bench_rls              # 61 dev questions × dense/keyword/hybrid × 3 rounds

Each question runs twice per round, interleaved so drift hits both equally:
- owner:  a plain session (connection owner → RLS bypassed, only the explicit `WHERE tenant_id` filters apply)
- rls:    a tenant-bound session (SET LOCAL ROLE ciq_tenant + app.tenant_id → Postgres adds the policies)
Both open a new session per question, like a request does. Query embeddings are cached so the timing is database +
fusion, not the ONNX model. The hits must be identical: RLS is a second wall, it must not change any result.
Then EXPLAIN ANALYZE of one keyword query under both, to see whether the full-text GIN index is still used.
"""

import argparse
import asyncio
import json
import statistics
import time
from pathlib import Path

from sqlalchemy import select

from app import db
from app.auth import TenantContext
from app.config import get_settings
from app.embeddings import get_embedding_provider
from app.models import Role, Tenant
from app.rerank import get_reranker
from app.retrieval.keyword import keyword_query
from app.retrieval.service import search

DATASET = Path(__file__).resolve().parents[1] / "datasets" / "rag" / "retrieval_dev.jsonl"


class CachedEmbedder:
    def __init__(self, inner) -> None:
        self.inner, self.cache = inner, {}

    def embed_query(self, q: str) -> list[float]:
        if q not in self.cache:
            self.cache[q] = self.inner.embed_query(q)
        return self.cache[q]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.inner.embed_documents(texts)


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, round(p * (len(xs) - 1)))]


async def run_one(variant: str, tenant: TenantContext, q: str, mode: str, embedder, reranker) -> tuple[float, list]:
    session = db.tenant_session(tenant.tenant_id) if variant == "rls" else db.SessionLocal()
    async with session:
        t = time.perf_counter()
        res = await search(session, tenant, q, embedder=embedder, reranker=reranker, mode=mode, top_k=5, rerank=False)
        ms = (time.perf_counter() - t) * 1000
    return ms, [h.chunk_id for h in res.hits]


async def explain(tenant: TenantContext, q: str) -> dict[str, str]:
    """The plan of the keyword query, as owner and under RLS (compiled from the real query builder)."""
    stmt = keyword_query(tenant, q, 20)
    plans = {}
    for variant in ("owner", "rls"):
        session = db.tenant_session(tenant.tenant_id) if variant == "rls" else db.SessionLocal()
        async with session:
            conn = await session.connection()  # begins the transaction → the tenant role is applied for "rls"
            compiled = stmt.compile(dialect=conn.dialect)
            params = tuple(compiled.params[k] for k in compiled.positiontup)
            sql = "EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF) " + str(compiled)
            rows = (await conn.exec_driver_sql(sql, params)).scalars().all()
        plans[variant] = "\n".join(rows)
    return plans


async def main(rounds: int) -> None:
    s = get_settings()
    await db.init_engine(s.database_url)
    assert db.SessionLocal is not None
    embedder, reranker = CachedEmbedder(get_embedding_provider()), get_reranker()
    cases = [json.loads(line) for line in DATASET.read_text().splitlines() if line.strip()]
    async with db.SessionLocal() as session:
        tenants = {t.slug: t.id for t in (await session.scalars(select(Tenant))).all()}

    def ctx(c: dict) -> TenantContext:
        return TenantContext(tenant_id=tenants[c["tenant"]], role=Role(c["role"]), api_key_id=tenants[c["tenant"]])

    for c in cases:  # warm-up: embeddings cached, pages in shared buffers, connections in the pool
        await run_one("owner", ctx(c), c["q"], "hybrid", embedder, reranker)
        await run_one("rls", ctx(c), c["q"], "hybrid", embedder, reranker)

    report: dict = {"questions": len(cases), "rounds": rounds, "modes": {}}
    for mode in ("dense", "keyword", "hybrid") if rounds else ():
        lat: dict[str, list[float]] = {"owner": [], "rls": []}
        different = 0
        for r in range(rounds):
            for i, c in enumerate(cases):
                order = ("owner", "rls") if (i + r) % 2 == 0 else ("rls", "owner")
                got = {}
                for variant in order:
                    ms, ids = await run_one(variant, ctx(c), c["q"], mode, embedder, reranker)
                    lat[variant].append(ms)
                    got[variant] = ids
                different += got["owner"] != got["rls"]
        report["modes"][mode] = {
            v: {
                "p50_ms": round(pct(x, 0.5), 2),
                "p95_ms": round(pct(x, 0.95), 2),
                "mean_ms": round(statistics.mean(x), 2),
            }
            for v, x in lat.items()
        }
        report["modes"][mode]["different_results"] = different
        m = report["modes"][mode]
        print(
            f"{mode:8} owner p50 {m['owner']['p50_ms']:6.2f} p95 {m['owner']['p95_ms']:6.2f} | "
            f"rls p50 {m['rls']['p50_ms']:6.2f} p95 {m['rls']['p95_ms']:6.2f} | different results: {different}"
        )

    acme = next(c for c in cases if c["tenant"] == "acme")
    plans = await explain(ctx(acme), acme["q"])
    report["keyword_plan"] = plans
    for v, p in plans.items():
        print(f"\n--- keyword plan, {v} ---\n{p}")

    out = Path("datasets/rag/results") / f"rls_bench_{time.strftime('%Y%m%dT%H%M%S')}.json"
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(f"\nsaved {out}")
    await db.dispose_engine()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=3)
    asyncio.run(main(ap.parse_args().rounds))
