"""What reaches the prompt, without the answering model (M6, note 14).

    uv run python -m scripts.eval_context --tag rerank                        # current settings, all 150 questions
    MULTI_PART_RERANK=false uv run python -m scripts.eval_context --tag base
    QUERY_PLANNER=auto LLM_PROVIDER=gemini uv run python -m scripts.eval_context --types multi_hop --tag planner

Per golden question it runs the production `prepare_answer` (tenant session + RLS, weak-evidence gate, multi-part
handling, corroboration, context assembly) and checks the evidence the model would get:
- evidence_recall  expected documents among the included passages (same definition as eval_generation)
- fact_recall      golden `evidence_facts` (multi-hop rows): the needed fact itself, by regex, in an included
                   passage of the right document. Finer than evidence_recall: the right document can arrive with
                   the wrong chunk, and then the model says "the evidence does not mention …".
- forbidden        forbid_docs the asking tenant/role may not see, found in the evidence (must be 0)
- prepare ms       p50/p95 for flagged (multi-part) and other questions: what multi-part handling costs
No answering-LLM calls: free and repeatable, except with QUERY_PLANNER on (one planner call per flagged question).
Gate abstentions are logged to query_logs like any question (prepare_answer's normal path).
"""

import argparse
import asyncio
import json
import time
from datetime import UTC, datetime

from sqlalchemy import select

from app import db
from app.auth import TenantContext
from app.config import get_settings
from app.generation.service import AnswerResult, prepare_answer
from app.llm import get_llm_provider
from app.models import Document, Role, Tenant
from scripts.eval_generation import GOLDEN, RESULTS, fact_recall, mean, pct, pipeline_config, stem


def _type_summary(rows: list[dict]) -> dict:
    return {
        "n": len(rows),
        "evidence_recall": mean([r["evidence_recall"] for r in rows if r["evidence_recall"] is not None]),
        "fact_recall": mean([r["fact_recall"] for r in rows if r["fact_recall"] is not None]),
    }


async def main(types: set[str] | None, ids: set[str] | None, tag: str, k: int, pace: float) -> None:
    s = get_settings()
    await db.init_engine(s.database_url)
    assert db.SessionLocal is not None
    llm = get_llm_provider() if s.query_planner != "off" else None
    cases = [json.loads(line) for line in GOLDEN.read_text().splitlines() if line.strip()]
    cases = [c for c in cases if (not types or c["type"] in types) and (not ids or c["id"] in ids)]

    async with db.SessionLocal() as session:
        tenants = {t.slug: t for t in (await session.scalars(select(Tenant))).all()}
        slug_by_id = {t.id: slug for slug, t in tenants.items()}
        own_stems: dict[str, set[str]] = {slug: set() for slug in tenants}
        for title, tid in (await session.execute(select(Document.title, Document.tenant_id))).all():
            own_stems[slug_by_id[tid]].add(stem(title))

    rows: list[dict] = []
    for i, c in enumerate(cases, 1):
        if pace and llm and i > 1:
            await asyncio.sleep(pace)
        t = tenants[c["tenant"]]
        tenant = TenantContext(tenant_id=t.id, role=Role(c["role"]), api_key_id=t.id)
        t0 = time.perf_counter()
        async with db.tenant_session(t.id) as ts:
            prep = await prepare_answer(ts, tenant, c["question"], top_k=k, llm=llm)
        ms = (time.perf_counter() - t0) * 1000
        trace, plan = (prep.context, prep.plan) if isinstance(prep, AnswerResult) else (prep.trace, prep.plan)
        included = [(stem(e.document_title), e.text) for e in trace.included]
        docs = {d for d, _ in included}
        expected, forbid = set(c["expected_docs"]), set(c.get("forbid_docs") or [])
        # same rule as eval_generation: a forbidden stem is a leak unless the tenant owns one (and may read it)
        own = own_stems[c["tenant"]]
        leaked = (forbid - own) | (forbid & own if c["role"] == "member" else set())
        rows.append(
            {
                "id": c["id"],
                "type": c["type"],
                "gate_abstained": isinstance(prep, AnswerResult),
                "evidence_recall": len(expected & docs) / len(expected) if expected else None,
                "fact_recall": fact_recall(c, included),
                "forbidden": sorted(leaked & docs),
                "multi_part": {
                    "signals": plan.signals,
                    "reranked": plan.reranked,
                    "search_queries": plan.queries,
                    "planner_tokens": plan.input_tokens + plan.output_tokens,
                    "planner_error": plan.error,
                },
                "prepare_ms": round(ms, 1),
                "evidence": [d for d, _ in included],
            }
        )
        r = rows[-1]
        print(
            f"  [{i}/{len(cases)}] {c['id']} {c['type']:12} ev={r['evidence_recall']} facts={r['fact_recall']} "
            f"{'flagged ' if plan.signals else ''}{'planned ' if plan.queries else ''}{ms:.0f}ms"
        )
    await db.dispose_engine()

    flagged = [r for r in rows if r["multi_part"]["signals"]]
    other = [r for r in rows if not r["multi_part"]["signals"]]
    summary = {
        "tag": tag,
        "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
        "questions": len(rows),
        "k": k,
        "pipeline": pipeline_config(),
        "evidence_recall": mean([r["evidence_recall"] for r in rows if r["evidence_recall"] is not None]),
        "fact_recall": mean([r["fact_recall"] for r in rows if r["fact_recall"] is not None]),
        "questions_with_every_fact": f"{sum(1 for r in rows if r['fact_recall'] == 1.0)}"
        f"/{sum(1 for r in rows if r['fact_recall'] is not None)}",
        "forbidden_in_evidence": sum(len(r["forbidden"]) for r in rows),
        "multi_part": {
            "flagged": len(flagged),
            "planned": sum(1 for r in flagged if r["multi_part"]["search_queries"]),
            "planner_errors": sum(1 for r in rows if r["multi_part"]["planner_error"]),
            "planner_tokens": sum(r["multi_part"]["planner_tokens"] for r in rows),
        },
        "prepare_ms": {
            "flagged_p50": pct([r["prepare_ms"] for r in flagged], 0.5),
            "flagged_p95": pct([r["prepare_ms"] for r in flagged], 0.95),
            "other_p50": pct([r["prepare_ms"] for r in other], 0.5),
            "other_p95": pct([r["prepare_ms"] for r in other], 0.95),
        },
        "by_type": {t: _type_summary([r for r in rows if r["type"] == t]) for t in sorted({r["type"] for r in rows})},
    }
    print(json.dumps(summary, indent=2))
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"context_{tag}_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    out.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2) + "\n")
    print(f"saved {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--types", type=str, default=None, help="comma-separated golden types")
    ap.add_argument("--ids", type=str, default=None, help="comma-separated golden ids")
    ap.add_argument("--tag", type=str, default="run")
    ap.add_argument("--k", type=int, default=8)
    ap.add_argument("--pace", type=float, default=0.0, help="seconds between planner calls (free-tier limits)")
    a = ap.parse_args()
    asyncio.run(
        main(
            set(a.types.split(",")) if a.types else None,
            set(a.ids.split(",")) if a.ids else None,
            a.tag,
            a.k,
            a.pace,
        )
    )
