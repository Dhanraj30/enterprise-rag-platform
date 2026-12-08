"""What tracing costs, and what a trace shows (note 12). Needs Postgres + Redis + Jaeger (`docker compose up -d`).

    uv run python -m scripts.measure_tracing overhead --rounds 3      # TRACING=off vs otlp, /search, 61 questions
    uv run python -m scripts.measure_tracing ask --provider gemini     # one live /ask, then its trace from Jaeger
    uv run python -m scripts.measure_tracing show <trace_id>           # any trace from Jaeger, as a tree

`overhead` starts TWO servers from this checkout, identical except TRACING (off on :8011, otlp on :8012), and sends
every request to both, alternating which goes first, so machine noise (other processes, thermal throttling, the
database cache) hits both equally. /search is the retrieval path without the LLM: it has the most spans per
millisecond of work (server span, FastAPI's operation spans, retrieve.*, one span per SQL statement), so it is the
worst case for relative overhead; on /ask the LLM's ~1 s hides it completely.
Rate limits are lifted for the run (RATE_LIMIT_PER_MINUTE) so 429s don't pollute the timings.
Output: datasets/rag/results/tracing_overhead_<timestamp>.json
"""

import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = ROOT / "datasets" / "rag" / "retrieval_dev.jsonl"
KEYS = ROOT / "data" / "seed-keys.json"
RESULTS = ROOT / "datasets" / "rag" / "results"
JAEGER = "http://localhost:16686"


def pct(xs: list[float], p: float) -> float:
    s = sorted(xs)
    return s[min(len(s) - 1, int(round(p / 100 * (len(s) - 1))))]


def key_for(keys: dict[str, str], tenant: str, role: str) -> str:
    return keys[f"{tenant}-{role.replace('_', '-')}"]


def start_server(port: int, tracing: str, extra_env: dict[str, str] | None = None) -> subprocess.Popen:
    env = os.environ | {
        "TRACING": tracing,
        "OTEL_SERVICE_NAME": f"contextiq-api-{tracing}",
        "RATE_LIMIT_PER_MINUTE": "1000000",
        "ASK_RATE_LIMIT_PER_MINUTE": "1000000",
        "LOG_LEVEL": "WARNING",
    }
    env |= extra_env or {}
    cmd = [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"]
    return subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


async def wait_ready(c: httpx.AsyncClient, base: str) -> None:
    for _ in range(120):
        try:
            if (await c.get(f"{base}/health")).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        await asyncio.sleep(0.5)
    raise RuntimeError(f"{base} did not start")


async def timed_search(c: httpx.AsyncClient, base: str, key: str, q: str) -> float:
    t = time.perf_counter()
    r = await c.post(f"{base}/search", headers={"X-API-Key": key}, json={"query": q, "mode": "hybrid", "top_k": 5})
    ms = (time.perf_counter() - t) * 1000
    r.raise_for_status()
    return ms


async def overhead(args: argparse.Namespace) -> None:
    keys = json.loads(KEYS.read_text())
    rows = [json.loads(line) for line in QUESTIONS.read_text().splitlines() if line.strip()]
    servers = {"off": ("http://127.0.0.1:8011", 8011), "otlp": ("http://127.0.0.1:8012", 8012)}
    since = datetime.now(UTC)
    procs = [start_server(port, mode) for mode, (_, port) in servers.items()]
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            for base, _ in servers.values():
                await wait_ready(c, base)
            for r in rows[:10]:  # warm-up: model load, connection pools, Postgres buffers
                for base, _ in servers.values():
                    await timed_search(c, base, key_for(keys, r["tenant"], r["role"]), r["q"])
            ms: dict[str, list[float]] = {"off": [], "otlp": []}
            for rnd in range(args.rounds):
                for i, r in enumerate(rows):
                    order = ["off", "otlp"] if (i + rnd) % 2 == 0 else ["otlp", "off"]
                    for mode in order:
                        ms[mode].append(
                            await timed_search(c, servers[mode][0], key_for(keys, r["tenant"], r["role"]), r["q"])
                        )
            await asyncio.sleep(6)  # BatchSpanProcessor exports every 5 s; let the last batch go out
            exported = await _jaeger_trace_count(c, "contextiq-api-otlp", since)
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            p.wait(timeout=10)

    summary = {m: {"n": len(v), "p50": pct(v, 50), "p95": pct(v, 95), "mean": sum(v) / len(v)} for m, v in ms.items()}
    for stat in ("p50", "p95", "mean"):
        summary[f"delta_{stat}_ms"] = summary["otlp"][stat] - summary["off"][stat]
    summary["traces_in_jaeger"] = exported  # expected: measured + 10 warm-up + the /health readiness polls
    print(json.dumps(summary, indent=2))
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"tracing_overhead_{datetime.now(UTC):%Y%m%dT%H%M%S}.json"
    out.write_text(
        json.dumps(
            {
                "endpoint": "/search hybrid top_k=5",
                "questions": len(rows),
                "rounds": args.rounds,
                "summary": summary,
                "raw_ms": ms,
                "note": "client-side latency, two servers side by side, alternating order; same machine as Postgres",
            },
            indent=1,
        )
    )
    print(f"saved {out.relative_to(ROOT)}")


# Jaeger v2 serves the OTLP-shaped query API under /api/v3 (the v1 /api/traces JSON API is gone in 2.x).


def _otlp_spans(payload: dict) -> list[dict]:
    out = []
    for rs in (payload.get("result") or {}).get("resourceSpans") or []:
        service = next(
            (a["value"].get("stringValue") for a in rs["resource"]["attributes"] if a["key"] == "service.name"), "?"
        )
        for ss in rs.get("scopeSpans") or []:
            for sp in ss.get("spans") or []:
                sp["_service"], sp["_scope"] = service, ss["scope"]["name"]
                out.append(sp)
    return out


def _attr(sp: dict, key: str) -> object:
    for a in sp.get("attributes") or []:
        if a["key"] == key:
            v = a["value"]
            return next(iter(v.values())) if v else None
    return None


async def _jaeger_trace_count(c: httpx.AsyncClient, service: str, since: datetime) -> int:
    """Traces this service exported since `since` (this run only)."""
    r = await c.get(
        f"{JAEGER}/api/v3/traces",
        params={
            "query.service_name": service,
            "query.start_time_min": f"{since:%Y-%m-%dT%H:%M:%S}Z",
            "query.start_time_max": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%S}Z",
            "query.search_depth": 10_000,
        },
    )
    return len({sp["traceId"] for sp in _otlp_spans(r.json())}) if r.status_code == 200 else -1


# --- one live /ask and its trace -----------------------------------------------------------------------------


async def ask(args: argparse.Namespace) -> None:
    """Fresh server, then each question once: the first shows a new replica's first request, the rest steady state."""
    keys = json.loads(KEYS.read_text())
    env = {"LLM_PROVIDER": args.provider} if args.provider else {}
    proc = start_server(8013, "otlp", env)
    trace_ids = []
    try:
        async with httpx.AsyncClient(timeout=120) as c:
            await wait_ready(c, "http://127.0.0.1:8013")
            for q in args.question or ["How many days of annual leave do employees get?"]:
                r = await c.post(
                    "http://127.0.0.1:8013/ask/stream" if args.stream else "http://127.0.0.1:8013/ask",
                    headers={"X-API-Key": keys["acme-member"]},
                    json={"question": q},
                )
                if args.stream:
                    final = [f for f in r.text.split("\n\n") if f.startswith("event: final")]
                    body = json.loads(final[0].split("data: ", 1)[1]) if final else {}
                else:
                    body = r.json()
                print(f"HTTP {r.status_code} trace {r.headers.get('x-trace-id')} abstained={body.get('abstained')}")
                trace_ids.append(r.headers["x-trace-id"])
                await asyncio.sleep(args.pace)
            await asyncio.sleep(6)  # let the batch exporter flush
    finally:
        proc.terminate()
        proc.wait(timeout=10)
    for t in trace_ids:
        await show_trace(t)
        print()


async def show_trace(trace_id: str) -> None:
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.get(f"{JAEGER}/api/v3/traces/{trace_id}")
    r.raise_for_status()
    spans = {sp["spanId"]: sp for sp in _otlp_spans(r.json())}
    kids: dict[str | None, list[dict]] = {}
    for sp in spans.values():
        parent = sp.get("parentSpanId") or None
        kids.setdefault(parent if parent in spans else None, []).append(sp)
    t0 = min(int(sp["startTimeUnixNano"]) for sp in spans.values())
    keep = (
        "gen_ai.usage.input_tokens",
        "gen_ai.usage.output_tokens",
        "llm.time_to_first_token_ms",
        "results",
        "hits",
        "included",
        "flagged",
        "citations",
        "hit",
        "added",
        "chunks",
        "http.response.status_code",
    )

    def show(pid: str | None, depth: int) -> None:
        for sp in sorted(kids.get(pid, []), key=lambda x: int(x["startTimeUnixNano"])):
            start, end = int(sp["startTimeUnixNano"]), int(sp["endTimeUnixNano"])
            tags = {k: _attr(sp, k) for k in keep if _attr(sp, k) is not None}
            links = len(sp.get("links") or [])
            name = f"{'  ' * depth}{sp['name']}"
            line = f"{name:<44} +{(start - t0) / 1e6:8.1f} ms {(end - start) / 1e6:9.1f} ms"
            print(line + (f"  {tags}" if tags else "") + (f"  links={links}" if links else ""))
            for ev in sp.get("events") or []:
                at = (int(ev["timeUnixNano"]) - start) / 1e6
                attrs = {a["key"]: next(iter(a["value"].values())) for a in ev.get("attributes") or []}
                print(f"{'  ' * (depth + 1)}· {ev['name']} at +{at:.1f} ms {attrs or ''}")
            show(sp["spanId"], depth + 1)

    services = sorted({sp["_service"] for sp in spans.values()})
    print(f"trace {trace_id}: {len(spans)} spans from {', '.join(services)}")
    show(None, 0)


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    o = sub.add_parser("overhead")
    o.add_argument("--rounds", type=int, default=3)
    a = sub.add_parser("ask")
    a.add_argument("--provider", default=None, help="override LLM_PROVIDER for this run (e.g. gemini)")
    a.add_argument("--question", action="append", help="repeatable; default: one leave-policy question")
    a.add_argument("--pace", type=float, default=2.0, help="seconds between questions (free-tier rate limits)")
    a.add_argument("--stream", action="store_true")
    s = sub.add_parser("show")
    s.add_argument("trace_id")
    args = ap.parse_args()
    if args.cmd == "overhead":
        asyncio.run(overhead(args))
    elif args.cmd == "ask":
        asyncio.run(ask(args))
    else:
        asyncio.run(show_trace(args.trace_id))


if __name__ == "__main__":
    main()
