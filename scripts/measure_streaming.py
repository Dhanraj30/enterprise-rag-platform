"""Live latency of POST /ask vs POST /ask/stream against a running server (note 09).

    uv run uvicorn app.main:app --port 8000                       # other terminal, real .env (Groq)
    uv run python -m scripts.measure_streaming --limit 8 --pace 35
    uv run python -m scripts.measure_streaming --disconnect-check  # also: close one stream early, check the log

Per question: bump the tenant's corpus version (so neither call is a cache hit), then call both endpoints,
alternating which goes first (Groq caches prompt prefixes; the second call of a pair could be faster). Measured on
the client, from sending the request:

    /ask         total       — nothing can be shown before the whole JSON arrives
    /ask/stream  headers     — 200 sent (retrieval done, provider accepted the request)
                 evidence    — the "Reading N passages" line can be shown
                 first_text  — first non-empty `delta`: the user starts reading
                 final       — validated answer + citations (≈ /ask total)

Costs 2 LLM calls per question (+1 with --disconnect-check). Groq free tier ≈ 8k tokens/min → use --pace.
Output: datasets/rag/results/streaming_<tag>_<timestamp>.json
"""

import argparse
import asyncio
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
from sqlalchemy import select, text

from app import cache, db
from app.config import get_settings
from app.models import Tenant

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "datasets" / "rag" / "golden.jsonl"
RESULTS = ROOT / "datasets" / "rag" / "results"


def pct(xs: list[float], p: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, round(p * (len(xs) - 1)))], 1)


def ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 1)


async def call_ask(c: httpx.AsyncClient, headers: dict, q: str) -> dict:
    t0 = time.perf_counter()
    r = await c.post("/ask", headers=headers, json={"question": q, "include_trace": False})
    out: dict = {"status": r.status_code, "total": ms(t0)}
    if r.status_code == 200:
        body = r.json()
        out |= {
            "cached": body["cached"],
            "abstained": body["abstained"],
            "server": body["latency_ms"],
            "output_tokens": body["usage"]["output_tokens"],
        }
    return out


async def call_stream(c: httpx.AsyncClient, headers: dict, q: str, *, stop_after: str | None = None) -> dict:
    t0 = time.perf_counter()
    out: dict = {"deltas": 0}
    async with c.stream("POST", "/ask/stream", headers=headers, json={"question": q, "include_trace": False}) as r:
        out["status"], out["headers"] = r.status_code, ms(t0)
        if r.status_code != 200:
            await r.aread()
            return out
        buf, text_parts = "", []
        async for piece in r.aiter_text():
            buf += piece
            while "\n\n" in buf:
                frame, buf = buf.split("\n\n", 1)
                lines = dict(line.split(": ", 1) for line in frame.split("\n") if ": " in line)
                event, data = lines.get("event"), json.loads(lines.get("data", "{}"))
                if event == "evidence":
                    out["evidence"] = ms(t0)
                    if stop_after == "evidence":
                        return out  # leaving the block closes the connection while the model is still working
                elif event == "delta" and data["text"]:
                    out["deltas"] += 1
                    text_parts.append(data["text"])
                    if "first_text" not in out:
                        out["first_text"] = ms(t0)
                elif event == "final":
                    out |= {
                        "final": ms(t0),
                        "cached": data["cached"],
                        "abstained": data["abstained"],
                        "server": data["latency_ms"],
                        "output_tokens": data["usage"]["output_tokens"],
                        "streamed_equals_final": "".join(text_parts) == data["answer"],
                    }
                elif event == "error":
                    out["error"] = data
    return out


async def main(a: argparse.Namespace) -> None:
    s = get_settings()
    keys = json.loads((s.data_dir / "seed-keys.json").read_text())
    headers = {"X-API-Key": keys[a.key_label]}  # read from the git-ignored seed file; never printed
    slug = a.key_label.split("-")[0]
    await db.init_engine(s.database_url)
    await cache.init_redis(s.redis_url)
    assert db.SessionLocal is not None
    async with db.SessionLocal() as session:
        tenant_id = (await session.scalar(select(Tenant).where(Tenant.slug == slug))).id

    types = set(a.types.split(","))
    rows = [json.loads(line) for line in GOLDEN.read_text().splitlines() if line.strip()]
    rows = [r for r in rows if r["tenant"] == slug and r["role"] == "member" and r["type"] in types]
    rows = [r for r in rows if not r.get("must_abstain") and (not a.ids or r["id"] in a.ids.split(","))][: a.limit]

    results = []
    async with httpx.AsyncClient(base_url=a.base_url, timeout=120.0) as c:
        await c.post("/search", headers=headers, json={"query": "warm up the embedding model"})  # no LLM call
        for i, row in enumerate(rows):
            if i:
                await asyncio.sleep(a.pace)
            pair: dict = {"id": row["id"], "type": row["type"]}
            order = ["ask", "stream"] if i % 2 == 0 else ["stream", "ask"]
            for j, kind in enumerate(order):
                if j:
                    await asyncio.sleep(a.pace)
                await cache.bump_corpus_version(tenant_id)  # a fresh cache namespace: no hit possible
                pair[kind] = await (call_ask if kind == "ask" else call_stream)(c, headers, row["question"])
            results.append(pair)
            st, ak = pair["stream"], pair["ask"]
            print(
                f"{row['id']:5} ask total {ak.get('total'):>7} ms | stream first text {st.get('first_text', '-'):>7} ms"
                f", final {st.get('final', '-'):>7} ms, {st['deltas']} deltas,"
                f" same text: {st.get('streamed_equals_final')}",
                flush=True,
            )

        disconnect = None
        if a.disconnect_check:
            await asyncio.sleep(a.pace)
            await cache.bump_corpus_version(tenant_id)
            q = "How long can unused annual leave be carried over?"
            # Disconnect after `evidence`, while the model is still reasoning. (Disconnecting after the first text is
            # too late on Groq: the whole answer arrives within milliseconds, and the server finishes normally.)
            partial = await call_stream(c, headers, q, stop_after="evidence")
            await asyncio.sleep(3.0)  # let the server notice the disconnect and write its log row
            async with db.SessionLocal() as session:
                row = (
                    await session.execute(
                        text(
                            "SELECT abstain_reason, input_tokens, output_tokens, total_ms FROM query_logs "
                            "WHERE tenant_id = :t AND question = :q ORDER BY created_at DESC LIMIT 1"
                        ),
                        {"t": tenant_id, "q": q},
                    )
                ).first()
            disconnect = {"client": partial, "logged": dict(row._mapping) if row else None}
            print("disconnect check:", disconnect, flush=True)

    ok = [r for r in results if r["ask"].get("status") == 200 and "final" in r["stream"]]

    def col(kind: str, field: str) -> list[float]:
        return [r[kind][field] for r in ok if field in r[kind]]

    summary = {
        "n": len(ok),
        "n_failed": len(results) - len(ok),
        "ask_total": {"p50": pct(col("ask", "total"), 0.5), "p95": pct(col("ask", "total"), 0.95)},
        "stream_headers": {"p50": pct(col("stream", "headers"), 0.5), "p95": pct(col("stream", "headers"), 0.95)},
        "stream_evidence": {"p50": pct(col("stream", "evidence"), 0.5), "p95": pct(col("stream", "evidence"), 0.95)},
        "stream_first_text": {
            "p50": pct(col("stream", "first_text"), 0.5),
            "p95": pct(col("stream", "first_text"), 0.95),
        },
        "stream_final": {"p50": pct(col("stream", "final"), 0.5), "p95": pct(col("stream", "final"), 0.95)},
        "deltas_p50": pct(col("stream", "deltas"), 0.5),
        "streamed_text_equals_final": sum(1 for r in ok if r["stream"].get("streamed_equals_final")),
        "disconnect_check": disconnect,
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"streaming_{a.tag}_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    out.write_text(json.dumps({"summary": summary, "rows": results}, indent=2, default=str))
    print(json.dumps(summary, indent=2, default=str))
    print(f"→ {out.relative_to(ROOT)}")
    await cache.close_redis()
    await db.dispose_engine()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--key-label", default="acme-member", help="label in data/seed-keys.json")
    ap.add_argument("--types", default="direct,multi_hop,temporal")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--pace", type=float, default=35.0, help="seconds between LLM calls (free-tier TPM limits)")
    ap.add_argument("--ids", default=None, help="comma-separated golden ids (any type/tenant filter still applies)")
    ap.add_argument("--disconnect-check", action="store_true")
    ap.add_argument("--tag", default="groq")
    asyncio.run(main(ap.parse_args()))
