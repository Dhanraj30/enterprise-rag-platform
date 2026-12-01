# ContextIQ — Enterprise RAG Platform

Multi-tenant knowledge platform: organisations upload internal documents, employees ask questions, and get
answers grounded in retrieved evidence with citations, or an honest "not enough evidence".

> Work in progress, built milestone by milestone. Architecture, eval numbers and a demo link land here as they are measured.

## Stack

Python 3.12 · FastAPI · PostgreSQL 17 + pgvector (dense) + full-text search (sparse) · SQLAlchemy 2 (async) · Alembic ·
local ONNX embeddings/reranker (fastembed) · Claude API for generation · Docker Compose · GitHub Actions · pytest

## Run locally

```bash
cp .env.example .env
docker compose up -d --build        # api on :8000, postgres on :5432
curl localhost:8000/health          # {"status":"ok","db":"ok","pgvector":"0.8.x"}
```

## Develop

```bash
uv sync                             # installs Python 3.12 + deps into .venv
docker compose up -d db
uv run pytest -q
uv run ruff check . && uv run ruff format .
```

## Milestones

| # | Milestone | Status |
|---|-----------|--------|
| 1 | Skeleton: FastAPI + pgvector in Compose, health check, tests, CI | ✅ |
| 2 | Ingestion: upload → parse → chunk → embed → store, background worker (Postgres queue, retries), tenant isolation | ✅ |
| 3 | Retrieval: dense, keyword, hybrid (RRF), reranking, measured comparison | ✅ |
| 4 | Generation: provider adapter (Groq / Gemini / Ollama / Claude), context budget + trace, server-validated citations, abstention | ✅ (live numbers pending an API key) |
| 5 | Evaluation: golden set, recall@k, faithfulness, latency, cost | ⏳ |
| 6 | Agentic query planning | ⏳ |
| 7 | Guardrails & ops: prompt-injection defences, rate limits, tracing | ⏳ |
| 8 | Deploy on AWS, public demo | ⏳ |

## Try it

```bash
uv run python -m scripts.seed              # demo tenants + API keys → data/seed-keys.json
uv run python -m scripts.ingest_corpus     # 53 synthetic docs for two tenants → 500 chunks (~8 s on a laptop)
uv run python -m scripts.eval_retrieval    # recall@k / MRR / ACL leaks / latency per retrieval config

curl -s localhost:8000/search -H "X-API-Key: $ACME_KEY" -H 'content-type: application/json' \
  -d '{"query":"how many days of annual leave do I get?","mode":"hybrid","top_k":3}' | jq .

# grounded answer with citations (needs LLM_PROVIDER + its key in .env; see .env.example)
curl -s localhost:8000/ask -H "X-API-Key: $ACME_KEY" -H 'content-type: application/json' \
  -d '{"question":"how many days of annual leave do I get?"}' | jq '{answer, abstained, citations: [.citations[].document_title], usage, latency_ms}'
```

`/ask` returns the answer, validated citations (chunk → document/section/page/excerpt), any `dropped_citations` the
model invented, the context trace (which chunks were included/excluded and why), token usage, cost and latency.
Answers with no valid citation become abstentions by design.

## Retrieval numbers so far (dev set, 44 questions, k=5, local CPU)

| config | recall@5 | MRR | ACL leaks | p50 ms | p95 ms |
|---|---|---|---|---|---|
| dense (bge-small-en-v1.5, HNSW) | 1.000 | 0.925 | 0 | 5.8 | 8.2 |
| keyword (Postgres FTS, OR terms) | 0.976 | 0.873 | 0 | 1.4 | 2.2 |
| hybrid (RRF) | 1.000 | 0.937 | 0 | 7.6 | 9.2 |
| hybrid + cross-encoder rerank (top 30) | 1.000 | 0.917 | 0 | 154.4 | 185.9 |

The dev set is saturated (too easy); a harder 150-question golden set with faithfulness and abstention metrics is
Milestone 5. Keyword recall was 0.333 before switching from AND to OR term semantics — query construction mattered
more than any model choice.

Spec: [`ContextIQ_Claude (1).md`](./ContextIQ_Claude%20(1).md) · Corpus design: [`datasets/corpus/DESIGN.md`](./datasets/corpus/DESIGN.md)
