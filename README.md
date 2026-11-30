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
| 2 | Ingestion: upload → parse → chunk → embed → store, background worker, tenant isolation | 🔄 |
| 3 | Retrieval: dense, keyword, hybrid (RRF), reranking, measured comparison | ⏳ |
| 4 | Generation: grounded answers with citations, abstention | ⏳ |
| 5 | Evaluation: golden set, recall@k, faithfulness, latency, cost | ⏳ |
| 6 | Agentic query planning | ⏳ |
| 7 | Guardrails & ops: prompt-injection defences, rate limits, tracing | ⏳ |
| 8 | Deploy on AWS, public demo | ⏳ |

Spec: [`ContextIQ_Claude (1).md`](./ContextIQ_Claude%20(1).md)
