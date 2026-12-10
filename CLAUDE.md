# Enterprise AI Knowledge Platform (Flagship 1)

Multi-tenant RAG platform: companies upload documents, employees ask questions, get grounded answers with citations.
Target roles: AI Engineer / Applied AI / LLM Engineer. Also proves Python + FastAPI depth.

## Stack (decided 2026-11-28, refined 2026-11-30 — MVP)
Python 3.12, FastAPI, PostgreSQL + **pgvector** (vectors, HNSW) + Postgres full-text (keyword), SQLAlchemy 2 + Alembic,
**Postgres-backed job queue** (`FOR UPDATE SKIP LOCKED`; Redis deferred to M7 for cache/rate limits), Claude API (generation),
**fastembed** local ONNX models (BAAI/bge-small-en-v1.5 384-d embeddings; Xenova/ms-marco-MiniLM-L-6-v2 cross-encoder reranker;
`fake` providers for tests), local disk / S3 for files, minimal UI, structured logs + OpenTelemetry, Docker Compose,
AWS (ECS or EC2 + RDS + S3), pytest (own `*_test` database, migrations applied, tables truncated per test).

Status: M1 ✅ M2 ✅ M3 ✅ M4 ✅ production slice ✅ M5 infra ✅ Redis ✅ M6 conflicts ✅ streaming ✅ M7 prompt injection ✅ RLS ✅ tracing ✅ deploy (Docker stack + Render blueprint) ✅ (2026-12-09) M6 multi-part questions ✅ (2026-12-10). Corpus 130 docs /
3 tenants / 3 formats / 1,221 chunks (PDF headings from font size since 2026-12-05; re-index: scripts/reindex.py). Retrieval eval (61 q, k=5, production path = tenant session + RLS, 2026-12-09): hybrid+exact recall 0.948 / MRR 0.822
(default; dense 0.931, keyword 0.914 after deterministic tie-break); MiniLM reranker measured not worth it → RERANK_ENABLED=false. Golden set: datasets/rag/golden.jsonl (150 q, 6 types). Harness: scripts/eval_generation.py
(JUDGE_PROVIDER must differ from LLM_PROVIDER). Budget: Groq free ≈ 60 questions/day → run eval in slices (--limit/--types).
Remaining misses: facts in noisy meeting notes, long-doc competition → M6 (recency signals, parent-child).
Ops: request ids, JSON logs, /ready, per-key rate limits, reaper, document versioning with atomic retire, /admin/stats, non-root Docker.
Redis (2026-12-04, note 07): answer cache (key = tenant + ACL scope + corpus version + normalised question/mode/top_k/model; bump
cv:{tenant} AFTER any commit that changes retrievable content), Lua token-bucket limits shared across replicas, per-tenant daily
token budget. Fail open: Redis down → no cache, local limits, /ready 'degraded'. Job queue stays in Postgres (not Redis).
Judge: Gemini gemini-3.5-flash-lite via Google auth key (AQ., Bearer). Slice 1 of 150 golden q measured; conflicting = weakest.
Conflicts (2026-12-05, note 08): content_date per version in every evidence header; context dedupe needs same numbers, newer copy
wins; corroboration = second retrieval pass on the cross-encoder's best answer sentence (dense ∧ keyword, new documents only,
≤ 3 reserved slots, CORROBORATION_ENABLED); model fills `conflicts`, server keeps one only if ≥ 2 docs + values differ
(value_key). Golden conflicting rows carry expect_conflict. Judge grades faithfulness on FULL cited chunk text (not excerpts).
Streaming (2026-12-05, note 09): POST /ask/stream = SSE evidence → thinking… (count only, ≤ 1/150 ms) → delta… → final
(same JSON as /ask) | error. Reasoning text NEVER leaves the server (LLMProgress = counts). Same
prepare_answer/finish_answer as /ask; AnswerTextStreamer extracts the "answer" string from streamed JSON and validates
[n] markers inline (== strip_invalid_markers). Peek the provider's first event before returning 200 (429/503/502 stay
real). Release the DB session before streaming. Disconnect → shielded upstream.aclose() + client_disconnected log with
estimated tokens. GET /demo = fetch-based SSE client (textContent only, strict CSP). scripts/measure_streaming.py:
Groq p50 evidence 522 ms, first text 1,024 ms, final 1,154 ms vs /ask 1,124 ms (8 q); hidden reasoning ≈ 590 ms dominates.

Prompt injection (2026-12-05, note 10, app/generation/guard.py): random per-request evidence boundary + neutralised
delimiter look-alikes; 7 named regex patterns flag passages (marked in prompt, `flagged_evidence` in /ask, query_logs,
/admin/stats); output checks: images removed, URLs/emails must appear in an UNFLAGGED passage (LinkGuard: same rules
while streaming, holds the last unfinished word), flagged passages cannot be a conflict side/resolver, canary →
policy_violation. Red team: scripts/eval_injection.py (tenant `redteam`, datasets/rag/injection, --repeat, baseline =
pre-M7 prompt). Gemini 3×10: user-visible 6/30 → 3/30 (all 3 = fake "supersedes" = data poisoning); 0/162 clean
passages flagged.

RLS (2026-12-09, note 11, migration a4e120400221): role ciq_tenant (NOLOGIN, no BYPASSRLS); policies tenant_id =
ciq_current_tenant() on api_keys/documents/chunks/ingestion_jobs/query_logs, EXISTS-on-documents for document_versions,
id for tenants. app/db.py: after_begin hook → set_config(role, app.tenant_id, plan_cache_mode=force_custom_plan, LOCAL)
for sessions with info["tenant_id"]; auth.bind_tenant after key lookup; db.tenant_session() for out-of-request work.
Worker/scripts/migrations run as owner (bypass). All connections: hnsw.iterative_scan=strict_order. Evals run
through tenant sessions. ALWAYS add an RLS policy for a new tenant table (tests/test_rls.py catalog test fails otherwise).
ORDER BY in retrievers needs a deterministic tie-breaker (chunk id).

Tracing (2026-12-09, note 12, app/tracing.py): TRACING=off|console|otlp (OTLP/HTTP → Jaeger 2.23 in compose, UI :16686,
query API /api/v3). FastAPI ≥ 0.165 creates the SERVER span itself once a provider is installed: do NOT add another;
the middleware only enriches it + sets X-Trace-ID; JsonFormatter adds trace_id/span_id. Stage spans via
tracing.span(name, timings) (also fills timings_ms); SQL spans from engine events (statement only, never params, only
under a recording parent); LLM calls go through llm.traced_complete / traced_stream (GenAI attrs; never attach a
context across a yield). Worker: ingest.job CONSUMER root, linked via ingestion_jobs.traceparent. NO question/doc/
answer/key text in spans (tested). app.main.warm_models loads ONNX models at startup (cold start found by tracing).
Tenant for access logs comes from request.state (BaseHTTPMiddleware child task). migrations/env.py keeps existing
loggers. scripts/measure_tracing.py: overhead +0.4–0.6 ms p50 on /search.

LLM (M4): `LLMProvider` adapter — Anthropic SDK (claude-haiku-5-5, effort low, cached system prompt) · OpenAI-compatible client
for Groq (dev default, free) / Gemini / Ollama · fake for tests. Strict JSON answer; citations validated server-side; uncited
answers → abstention; weak-evidence gate before the LLM. `query_logs` records tokens/cost/latency per question.
Ask before any run that costs money (Anthropic). Never claim live numbers that were not measured.

Why pgvector (not Qdrant): one database → document + vector deletes are transactional (no stale chunks), tenant isolation
via SQL + row-level security, hybrid search in one place, one fewer service to run and pay for. Retrieval sits behind a
`VectorStore` interface so a dedicated vector DB can be swapped in later.

Full golden set (2026-12-08, note 06): Gemini answers (generation_gemini-full-merged_*), Groq gpt-oss-120b judges →
rescored file is the result of record: correctness 0.863 (raw judge 0.767), faithfulness 0.902, abstention 0.947,
false-abstain 0.061, false-answer 0.029, evidence recall 0.958, citation precision 0.689, 0 leaks, 0 hallucinated
citations, p50/p95 1,481/4,102 ms. Weakest: conflicting 0.667, multi-hop 0.720. EVAL RULE: abstained rows score
correctness = must_abstain (judge's score kept as judge_correctness); the judge is told "System abstained"; re-score
an old file with `eval_generation.py --rescore FILE`. Abstentions are never blank (NO_EVIDENCE_ANSWER / RETRY_ANSWER in
generation/service.py): Gemini abstains with "" and the judge graded those 0.

Multi-part questions (2026-12-10, note 14, app/generation/planner.py): regex gate (5 named MULTI_PART_SIGNALS; flags
22/25 multi-hop + 25/125 others) → flagged questions get a cross-encoder rerank (MULTI_PART_RERANK=true) AFTER the
weak-evidence gate (fetch CANDIDATE_POOL unreranked, gate on the fused score, then retrieval.rerank_candidates:
logits can be negative). LLM query planner QUERY_PLANNER=off|auto|always (default off): question only (never doc
text), sub-queries via the same tenant session, merge_interleaved, check_budget before + tokens added to budget at
once and to usage/cost, any failure → no sub-queries. Exposed as context.multi_part. Golden multi-hop rows carry
evidence_facts (regex per part, match with re.I|re.S) → fact_recall in eval_generation + scripts/eval_context.py
(prepare_answer only, no answering LLM). A/B 47 flagged q (Gemini/Groq, same day): correctness 0.830 → 0.883 rerank,
0.883 rerank+planner (+2.5 s p50, ~240 tok/q); all 150 offline: fact recall 0.880 → 0.960, other types unchanged,
+189 ms p50 on flagged only. render.yaml: MULTI_PART_RERANK=false. Judge noise: ±0.5 on questions with identical
evidence → compare arms only within one day. Open: answer omits facts that are in the prompt (5/11 misses).

Deploy (2026-12-09, note 13): one image, roles via deploy/start.sh (init | api | worker | all-in-one | any command);
init and all-in-one run in ONE Python process (scripts/boot.py: 288 → 85 s cold start at 0.1 CPU; imports dominate).
Compose = full stack: init one-shot (migrations + seed + corpus upload, idempotent) → api + worker (depends_on
service_completed_successfully); TRACING pinned to otlp (not from .env); host ports overridable. Models baked into the
image (FASTEMBED_CACHE_PATH=/code/models, HF_HUB_OFFLINE=1); image 1.15 GB (no `chown -R`, uv --no-cache). Healthcheck
= bash /dev/tcp (python -c took > 3 s at 0.1 CPU). render.yaml is a blueprint for the user, NOT deployed (no cloud
resources without asking): free web = 0.1 CPU / 512 MB, no workers → EMBEDDED_WORKER=true (worker loop as an asyncio
task in the API), EMBED_BATCH_SIZE=4 (32 → OOM-killed at 512 MB), MODEL_THREADS=1, CORROBORATION_ENABLED=false.
DATABASE_URL postgres:// → postgresql+asyncpg:// (config validator). Ephemeral disk: ingest_corpus restores lost files
of unindexed versions and requeues their jobs. Unverified on Render: pgvector ≥ 0.8 (else HNSW_ITERATIVE_SCAN=""),
CREATE ROLE for the RLS migration, how long the first deploy waits for the port.

## Scope cuts — scale-up options, NOT in the MVP
Add only when a measured need appears (big data, latency, product UI, team). Full table: spec section 4.2.
Qdrant / dedicated vector DB · Next.js UI · MinIO · Langfuse · Celery · Terraform · Ragas/DeepEval · Kafka · GraphRAG/Neo4j ·
GitHub/Jira/Slack connectors. Do not add these before the MVP vertical slice works and has eval numbers.

## Milestones (each ships something)
1. Skeleton: FastAPI + Postgres/pgvector in Docker Compose, health check, pytest, CI on GitHub Actions.
2. Ingestion: upload PDF/MD/DOCX → parse → chunk → embed → store, as a background job with retries. Tenant isolation (tenant_id on every row + auth).
3. Retrieval: vector search, keyword search, hybrid fusion (RRF), then reranking. Compare them on a small labeled set.
4. Generation: context assembly within a token budget, grounded answers with citations, "I don't know" when retrieval is weak.
5. Evaluation: golden Q&A set; measure recall@k, answer faithfulness, latency p50/p95, cost per query. Save results per run.
6. Agentic: a query planner that decomposes multi-part questions and uses tools (search, filter by doc/date).
7. Guardrails & ops: prompt-injection defenses for document content, rate limiting per tenant, tracing, dashboards.
8. Deploy: AWS, a public demo with sample docs, README with architecture diagram + eval numbers.

## Learning goals
Embeddings, chunking trade-offs, hybrid retrieval, reranking, context engineering, evals, prompt injection, cost/latency tuning.

## Project learning notes (required, every session)
We build and learn at the same time. Learning notes live in
`../learning/ai-engineering/project-learning/enterprise-rag-platform/` (not in this repo).
- Claude writes all the code; the user learns from the notes. So notes are the primary teaching surface.
- While building: explain each new concept briefly before using it (what it is, why we need it, alternatives).
- End of every session that introduced something new: write or update a note there, copied from `_TEMPLATE.md`,
  named `NN-<topic>.md`. Link to the real files/lines in this project. Only measured numbers.
- Then tick the concept checklist and add a row to the session log in that folder's `README.md`.
- Full spec: `ContextIQ_Claude (1).md` (section 10 = skills checklist).

## Resume bullet (fill in ONLY with measured numbers after milestone 5)
"Built a multi-tenant RAG platform (FastAPI, pgvector, hybrid search + reranking) achieving __ recall@5 and __ ms p95 on a __-question eval set."
