# ContextIQ — Enterprise RAG Platform

Multi-tenant knowledge platform: organisations upload internal documents, employees ask questions, and get
answers grounded in retrieved evidence with citations, or an honest "not enough evidence".

> Work in progress, built milestone by milestone. Architecture, eval numbers and a demo link land here as they are measured.

## Stack

Python 3.12 · FastAPI · PostgreSQL 17 + pgvector (dense) + full-text search (sparse) · Redis 7 · SQLAlchemy 2 (async) · Alembic ·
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
uv run python -m scripts.seed                   # demo tenants + API keys → data/seed-keys.json
uv run python -m scripts.build_corpus_formats   # render HR → DOCX, engineering → PDF from Markdown sources
uv run python -m scripts.ingest_corpus          # 130 docs / 3 tenants → 792 chunks (~31 s on a laptop)
uv run python -m scripts.eval_retrieval         # recall@k / MRR / ACL leaks / latency per retrieval config

curl -s localhost:8000/search -H "X-API-Key: $ACME_KEY" -H 'content-type: application/json' \
  -d '{"query":"how many days of annual leave do I get?","mode":"hybrid","top_k":3}' | jq .

# grounded answer with citations (needs LLM_PROVIDER + its key in .env; see .env.example)
curl -s localhost:8000/ask -H "X-API-Key: $ACME_KEY" -H 'content-type: application/json' \
  -d '{"question":"how many days of annual leave do I get?"}' | jq '{answer, abstained, citations: [.citations[].document_title], usage, latency_ms}'
```

`/ask` returns the answer, validated citations (chunk → document/section/page/excerpt), any `dropped_citations` the
model invented, the context trace (which chunks were included/excluded and why), token usage, cost and latency.
Answers with no valid citation become abstentions by design.

## Corpus

Synthetic but production-shaped, designed for evaluation (`datasets/corpus/DESIGN*.md` are the ground truth):
**130 documents, 3 tenants, 3 formats** (63 PDF, 15 DOCX, 52 Markdown) → 792 chunks. Includes a 4,500-word handbook,
policy versions that supersede each other, near-duplicate summaries, 30 templated meeting notes with planted decisions,
12 incident postmortems, 8 runbooks, restricted documents, and a third tenant that appears only in another tenant's
confidential memo (cross-tenant leak test). `scripts/build_corpus_formats.py` renders DOCX/PDF from Markdown sources.

## Retrieval numbers (dev set, 61 questions, 130-doc corpus, k=5, local CPU)

| config | recall@5 | MRR | ACL leaks | p50 ms | p95 ms |
|---|---|---|---|---|---|
| dense (bge-small-en-v1.5, HNSW) | 0.905 | 0.764 | 0 | 7.1 | 9.0 |
| keyword (Postgres FTS, OR terms) + exact identifiers | 0.871 | 0.620 | 0 | 2.3 | 7.1 |
| **hybrid (RRF of dense + keyword + exact) — default** | **0.957** | **0.833** | 0 | 9.0 | 13.1 |
| hybrid + MiniLM cross-encoder rerank | 0.905 | 0.736 | 0 | 549.2 | 646.1 |

Honest notes: on the earlier 53-doc corpus every config scored 1.000 (saturated). On the realistic corpus hybrid wins.
The small reranker *lowers* recall and MRR while costing ~500 ms, so it is **off by default** (`RERANK_ENABLED`) until a
stronger reranker is measured. Two eval-driven fixes so far: keyword recall 0.333 → 0.976 by switching AND → OR term
semantics, and hybrid 0.940 → 0.957 by adding a literal retriever for identifiers like `INC-2026-003` (which the text
parser otherwise splits into `inc`, `2026`, `003`). Remaining misses: facts buried in noisy meeting notes and
long-document competition (Milestone 6: recency signals, parent-child retrieval).

## Evaluation (Milestone 5)

`datasets/rag/golden.jsonl`: **150 questions** generated from the corpus design (not from document wording): 50 direct,
25 multi-hop, 20 temporal, 20 unanswerable, 15 conflicting (incl. 4 no-conflict controls), 20 ACL/isolation.
`scripts/eval_generation.py` runs the real `/ask` pipeline and reports abstention accuracy (false-abstain and
false-answer rates), evidence recall, citation precision, hallucinated citations, ACL leaks, LLM-judged correctness and
faithfulness (judge = a different model than the answerer), p50/p95 latency, tokens and cost per question. Runs are
sliced (`--limit`, `--types`) to fit free-tier budgets; results are versioned under `datasets/rag/results/`.
**First measured slice** (40 of 150 golden questions; answers by Groq `gpt-oss-120b`, judged by Gemini
`3.5-flash-lite`, a different model family):

| abstention accuracy | false-answer rate | evidence recall | hallucinated citations | ACL leaks | judged correctness | p50 / p95 |
|---|---|---|---|---|---|---|
| 1.000 (after a token-budget fix) | 0.000 | 0.919 | 0 | 0 | 0.756 | 984 / 1639 ms |

Correctness by type: ACL 1.00, unanswerable 1.00, multi-hop 0.92, direct 0.75, temporal 0.64, conflicting 0.43. The weak
spot is clear: when two documents disagree, the model tends to report one value instead of flagging the conflict
(Milestone 6 target). The remaining 110 questions run in daily slices within the free tier.

## Production features

Request ids (`X-Request-ID` in/out) with JSON structured logs · `/health` (liveness) and `/ready` (DB, pgvector, schema
at latest migration, LLM configured, queue depth) · per-API-key token-bucket rate limits with `Retry-After` · stale-job
reaper (lease) · document versioning: `PUT /documents/{id}` keeps the old version searchable until the new one is
indexed, then retires it atomically · `/admin/stats` (abstain rate, p50/p95, tokens, cost) · safe 500 envelope ·
non-root container with healthcheck · CI: lint, format, `alembic check`, tests, Docker build.

**Redis** (fail-open accelerator, never a source of truth): answer cache keyed by tenant + ACL scope + corpus
version (a content change bumps the version, so stale answers become unreachable instantly) — measured hit 5.6 ms vs
1,022 ms miss, 0 tokens · token-bucket rate limits shared across API replicas (atomic Lua script) · per-tenant daily
LLM token budget (429 until 00:00 UTC) · cache hit rate and budget usage in `/admin/stats`.

Spec: [`ContextIQ_Claude (1).md`](./ContextIQ_Claude%20(1).md) · Corpus design: [`datasets/corpus/DESIGN.md`](./datasets/corpus/DESIGN.md)
