"""Retrieval evaluation on datasets/rag/retrieval_dev.jsonl against the ingested corpus.

    uv run python -m scripts.eval_retrieval [--k 5] [--out datasets/rag/results/retrieval_dev.json]

For each configuration (dense / keyword / hybrid, each with and without reranking) reports:
- recall@k : fraction of expected documents that appear (by title) in the top-k hits, averaged over questions
- hit@k    : 1 if *any* expected document is in the top-k (the "did we find it at all" number)
- MRR      : 1 / rank of the first expected document (0 if absent), averaged
- acl_leaks: number of forbidden documents that appeared for ACL questions (must be 0)
- p50 / p95 latency in ms (end-to-end search(), including query embedding and reranking)

Uses the real providers configured in .env, so run `scripts.ingest_corpus` first.
"""

import argparse
import asyncio
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path

from sqlalchemy import select, text

from app import db
from app.auth import TenantContext
from app.config import get_settings
from app.embeddings import get_embedding_provider
from app.models import Document, Role, Tenant
from app.rerank import get_reranker
from app.retrieval.service import search

DATASET = Path(__file__).resolve().parents[1] / "datasets" / "rag" / "retrieval_dev.jsonl"
CONFIGS = [
    ("dense", False),
    ("keyword", False),
    ("hybrid", False),
    ("dense", True),
    ("hybrid", True),
]


def pct(xs: list[float], p: float) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    return xs[min(len(xs) - 1, round(p * (len(xs) - 1)))]


async def main(k: int, out: Path, as_owner: bool, ef_search: int | None) -> None:
    settings = get_settings()
    await db.init_engine(settings.database_url)
    assert db.SessionLocal is not None
    embedder, reranker = get_embedding_provider(), get_reranker()
    cases = [json.loads(line) for line in DATASET.read_text().splitlines() if line.strip()]

    async with db.SessionLocal() as session:
        tenants = {t.slug: t for t in (await session.scalars(select(Tenant))).all()}
        titles = {Path(t).stem for t in (await session.scalars(select(Document.title))).all()}
        for c in cases:  # normalise expectations to stems as well
            c["expect"] = [Path(d).stem for d in c["expect"]]
            c["forbid"] = [Path(d).stem for d in c.get("forbid", [])]
        missing = {d for c in cases for d in c["expect"] + c["forbid"] if d not in titles}
        if missing:
            print(f"WARNING: expected documents not in DB: {sorted(missing)}")

        results: dict[str, dict] = {}
        per_tag: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
        for mode, rerank in CONFIGS:
            name = f"{mode}{'+rerank' if rerank else ''}"
            recalls, hits, mrrs, lat = [], [], [], []
            leaks = 0
            for c in cases:
                tenant = TenantContext(
                    tenant_id=tenants[c["tenant"]].id, role=Role(c["role"]), api_key_id=tenants[c["tenant"]].id
                )
                # Production path: a tenant-bound session (row-level security, note 11), new per question like a
                # request. --as-owner measures the old way (owner bypasses RLS; the planner then often picks an
                # exact scan instead of the HNSW index, so it is NOT what users get).
                s2 = db.SessionLocal() if as_owner else db.tenant_session(tenant.tenant_id)
                async with s2:
                    if ef_search:
                        await s2.execute(text(f"SET LOCAL hnsw.ef_search = {int(ef_search)}"))
                    t = time.perf_counter()
                    res = await search(
                        s2, tenant, c["q"], embedder=embedder, reranker=reranker, mode=mode, top_k=k, rerank=rerank
                    )
                    lat.append((time.perf_counter() - t) * 1000)
                # compare by stem: the same source may be ingested as .md, .pdf or .docx
                got = [Path(h.document_title).stem for h in res.hits]
                if c.get("forbid"):
                    leaks += sum(1 for d in got if d in c["forbid"])
                if not c["expect"]:
                    continue
                found = [d for d in c["expect"] if d in got]
                recall = len(found) / len(c["expect"])
                ranks = [got.index(d) + 1 for d in found]
                mrr = 1 / min(ranks) if ranks else 0.0
                recalls.append(recall)
                hits.append(1.0 if found else 0.0)
                mrrs.append(mrr)
                for tag in c["tags"]:
                    per_tag[name][tag].append(recall)
                if not found and not rerank and mode == "hybrid":  # misses of the production default config
                    print(f"  MISS [{name}] {c['id']}: {c['q']!r} → expected {c['expect']}, got {got[:3]}")
            results[name] = {
                "recall@k": round(statistics.mean(recalls), 3),
                "hit@k": round(statistics.mean(hits), 3),
                "mrr": round(statistics.mean(mrrs), 3),
                "acl_leaks": leaks,
                "p50_ms": round(pct(lat, 0.5), 1),
                "p95_ms": round(pct(lat, 0.95), 1),
                "n": len(recalls),
            }

    print(f"\nRetrieval eval  k={k}  questions={len(cases)}")
    print(f"embedding={settings.embedding_model}  reranker={settings.reranker_model}\n")
    print(f"| {'config':16} | recall@{k} | hit@{k} | MRR   | ACL leaks | p50 ms | p95 ms |")
    print("|------------------|----------|-------|-------|-----------|--------|--------|")
    for name, r in results.items():
        cells = [
            f"{name:16}",
            f"{r['recall@k']:8.3f}",
            f"{r['hit@k']:5.3f}",
            f"{r['mrr']:5.3f}",
            f"{r['acl_leaks']:9d}",
            f"{r['p50_ms']:6.1f}",
            f"{r['p95_ms']:6.1f}",
        ]
        print("| " + " | ".join(cells) + " |")

    print("\nrecall@k by tag (hybrid+rerank):")
    for tag, vals in sorted(per_tag["hybrid+rerank"].items()):
        print(f"  {tag:12} {statistics.mean(vals):.3f}  (n={len(vals)})")

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {
                "k": k,
                "questions": len(cases),
                "embedding_model": settings.embedding_model,
                "reranker_model": settings.reranker_model,
                "chunk_size_tokens": settings.chunk_size_tokens,
                "session": "owner" if as_owner else "tenant (RLS)",
                "hnsw_ef_search": ef_search or 40,
                "results": results,
                "by_tag_hybrid_rerank": {t: round(statistics.mean(v), 3) for t, v in per_tag["hybrid+rerank"].items()},
            },
            indent=2,
        )
        + "\n"
    )
    print(f"\nsaved {out}")
    await db.dispose_engine()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--out", type=Path, default=Path("datasets/rag/results/retrieval_dev.json"))
    ap.add_argument("--as-owner", action="store_true", help="bypass RLS (old measurement path, not production)")
    ap.add_argument("--ef-search", type=int, default=None, help="hnsw.ef_search for this run (pgvector default 40)")
    a = ap.parse_args()
    asyncio.run(main(a.k, a.out, a.as_owner, a.ef_search))
