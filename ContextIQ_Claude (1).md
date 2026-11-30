# ContextIQ --- Enterprise Context Intelligence Platform

## 1. Project mission

Build a production-oriented, multi-tenant enterprise knowledge platform.
An organization connects internal knowledge sources, ingests and indexes
content, and lets authorized employees ask questions. Answers must be
grounded in retrieved evidence, show citations, respect source
permissions, and abstain when evidence is insufficient.

This is not a basic PDF chatbot. The engineering challenge is building a
reliable knowledge pipeline and retrieval/context system that can
operate across tenants, content types, and permission boundaries.

**Primary portfolio roles:** AI Engineer, Applied AI Engineer, LLM
Engineer, Backend Engineer (AI systems).

**Learning outcome:** You should be able to explain and implement
ingestion pipelines, document parsing, chunking, embeddings, hybrid
retrieval, reranking, RAG evaluation, context engineering,
multi-tenancy, access control, prompt-injection defenses, and production
observability.

## 2. Product experience and user stories

### Employee experience

-   Sign in to an organization workspace.
-   Search connected sources or upload a document.
-   Ask a question in natural language.
-   Receive an answer with citations, source title, section/page, and
    supporting excerpts.
-   Open a citation to inspect the original evidence.
-   Ask follow-up questions while retaining relevant conversation
    context.
-   See a clear "I could not find sufficient evidence" response when
    appropriate.

### Admin experience

-   Create a tenant and invite users.
-   Configure roles and groups.
-   Connect sources (start with local files; add GitHub and a simulated
    knowledge base later).
-   View ingestion status, failures, and document freshness.
-   Re-index or delete a source.
-   Inspect evaluation and retrieval quality reports.

### Required user stories

1.  A user asks a direct question answered by one document.
2.  A user asks a multi-hop question requiring multiple documents.
3.  A user asks about a recent policy change; the newest authoritative
    source should win.
4.  A user asks about content they are not allowed to access; no
    restricted evidence may leak.
5.  A user asks an unsupported question; the system abstains rather than
    fabricating.
6.  An admin deletes a source; its chunks and vectors become
    unavailable.
7.  A document is updated; the platform replaces stale indexed content
    safely.

## 3. Scope and non-goals

### MVP

-   Multi-tenant accounts and role-based access.
-   PDF, DOCX, Markdown, TXT ingestion.
-   Async ingestion and processing status.
-   Structure-aware chunking and metadata.
-   Embeddings and vector retrieval.
-   Keyword + vector hybrid retrieval.
-   Reranking.
-   Citation-grounded answers.
-   Conversation history with bounded context.
-   Evaluation dataset and regression runner.
-   Docker Compose local environment.

### Advanced

-   GitHub/Jira/Slack connectors.
-   Knowledge graph / GraphRAG.
-   Temporal retrieval and version-aware answers.
-   Parent-child retrieval.
-   Query decomposition and iterative retrieval.
-   Group-based document ACL synchronization.
-   Admin analytics and trace inspection.

### Non-goals initially

-   Training a foundation model.
-   Supporting every enterprise connector.
-   Autonomous write actions.
-   Kubernetes from day one.
-   Claiming enterprise compliance certifications.

## 4. Recommended technology stack

**Decision (2026-11-28): PostgreSQL + pgvector is the vector store.**
Vectors, chunks, documents, tenants and ACLs live in one database, so:
- Deleting/updating a document and its vectors happens in **one transaction** (no stale chunks, no two-system sync).
- Tenant isolation uses normal SQL scoping + Postgres row-level security, not only vector payload filters.
- Hybrid search = pgvector (dense) + Postgres full-text `tsvector` (sparse/keyword), fused with RRF in our code.
- One fewer service locally and on AWS (RDS supports pgvector), which fits an evenings/weekends build.
- pgvector HNSW handles millions of vectors; the demo needs thousands.

Retrieval goes through a small `VectorStore` interface so a dedicated vector DB can be added later without touching callers.

### 4.1 MVP stack (build this)

| Layer | Technology | Why / skills to learn |
|---|---|---|
| Backend | Python 3.12, FastAPI, Pydantic v2 | Typed APIs, dependency injection, async I/O |
| Relational + vector data | PostgreSQL, **pgvector** (HNSW), Postgres full-text search, SQLAlchemy 2, Alembic | Tenants, users, documents, ACLs, chunks, embeddings, keyword search — one DB |
| Cache / jobs | Redis; simple worker (arq / RQ / Dramatiq) | Background ingestion, retries, caching, rate limits |
| File storage | Local disk volume locally, S3 in cloud (behind a small storage interface) | Original files and parsed artifacts |
| LLM | Claude API behind a provider adapter | Generation, structured output, fallback |
| Embeddings | Hosted embeddings API or BGE family | Dimensions, similarity, model trade-offs |
| Reranking | BGE cross-encoder or hosted rerank API | Cross-encoder reranking |
| Parsing | PyMuPDF, python-docx, Markdown/TXT | Extraction quality and document structure |
| UI | Minimal: FastAPI-served HTML (or Streamlit) for upload, chat with citations, ingestion status | Enough for a demo |
| Observability | Structured JSON logs + OpenTelemetry traces; per-query retrieval trace stored in Postgres | Debug retrieval and generation |
| Evaluation | pytest + custom golden-set runner | Repeatable quality numbers (the resume numbers) |
| Deployment | Docker Compose locally; GitHub Actions; AWS ECS Fargate (or EC2) + RDS + S3 | Containers and cloud ops |

### 4.2 Scale-up / production options (only when a real need appears)

Add these only when there is a measured reason (data size, latency, team, or a feature that needs them). Each one is
also a good "how would you scale this?" interview answer.

| Option | Add when | Replaces / extends |
|---|---|---|
| **Qdrant** (or another dedicated vector DB) | Tens of millions of vectors, filtered ANN search too slow in pgvector, or need native sparse vectors | pgvector, via the `VectorStore` interface |
| **Next.js + TypeScript UI** | Product-level workspace and admin UI is needed | Minimal UI |
| **MinIO** | Need S3-compatible API locally / on-prem | Local disk storage |
| **Langfuse** | LLM trace inspection UI, prompt/version analytics | Postgres retrieval traces |
| **Celery** | Complex workflows, scheduling, many queues | Simple worker |
| **Terraform** | Repeatable multi-environment infrastructure | Manual / scripted AWS setup |
| **Ragas / DeepEval** | Want standard LLM-judge metrics next to our own | Custom runner (keep it) |
| **Kafka, Neo4j / GraphRAG, orchestration frameworks** | A concrete requirement that hybrid retrieval cannot meet (measure first) | — |
| **Connectors** (GitHub, Jira, Slack), group ACL sync | Real enterprise sources | File upload |

Do not add any 4.2 item until the MVP vertical slice works and has eval numbers.

## 5. High-level architecture

``` mermaid
flowchart LR
  U[Employee / Admin] --> WEB[Minimal Web UI]
  WEB --> API[FastAPI API]
  API --> AUTH[Auth + Tenant + RBAC]
  API --> PG[(PostgreSQL)]
  API --> OBJ[(Local disk / S3)]
  API --> Q[Job Queue]
  Q --> ING[Ingestion Workers]
  ING --> PARSE[Parse + Normalize]
  PARSE --> CHUNK[Structure-aware Chunking]
  CHUNK --> EMB[Embedding Service]
  EMB --> VDB[(PostgreSQL + pgvector)]
  ING --> PG
  API --> RET[Retrieval Service]
  RET --> ACL[ACL Filter]
  ACL --> HYB[Hybrid Search]
  HYB --> RERANK[Reranker]
  RERANK --> CTX[Context Builder]
  CTX --> LLM[LLM Gateway]
  LLM --> VAL[Citation / Grounding Validator]
  VAL --> API
  RET --> VDB
  RET --> PG
  API --> OBS[OpenTelemetry + logs]
  ING --> OBS
  RET --> OBS
```

### Query-time sequence

``` mermaid
sequenceDiagram
  participant E as Employee
  participant A as API
  participant S as Security Layer
  participant R as Retriever
  participant V as Vector/Keyword Index
  participant C as Context Builder
  participant L as LLM
  E->>A: Ask question
  A->>S: Resolve tenant, user, groups
  S-->>A: Authorized scope
  A->>R: Query + authorized scope
  R->>V: Dense + sparse retrieval
  V-->>R: Candidate chunks
  R->>R: ACL filter, deduplicate, rerank
  R-->>C: Ranked evidence
  C->>C: Token budget + evidence packing
  C->>L: Question + evidence + policy
  L-->>A: Draft answer + citation references
  A->>A: Validate citations and abstention
  A-->>E: Answer with citations
```

## 6. Core system design

### 6.1 Ingestion pipeline

1.  Receive upload or connector event.
2.  Authenticate caller and verify tenant/source ownership.
3.  Store original file in object storage; calculate content hash.
4.  Create document version and ingestion job in PostgreSQL.
5.  Worker extracts text and structural metadata.
6.  Normalize whitespace, tables, headings, page references, and source
    metadata.
7.  Chunk by document structure rather than arbitrary fixed character
    count.
8.  Generate embeddings in batches.
9.  Insert chunks + vectors into pgvector with tenant, document, version, ACL, page,
    section, and chunk metadata.
10. Mark document version indexed only after all expected chunks
    succeed.
11. Emit trace and ingestion metrics.

Use idempotency keys and content hashes to prevent duplicate ingestion.
Failed jobs must be retryable. Deletion must remove or tombstone object,
metadata, and vectors according to a documented retention policy.

### 6.2 Chunking strategy

Implement a baseline and compare it with alternatives: - Fixed token
windows with overlap (baseline). - Heading/section-aware Markdown and
HTML chunks. - PDF page + heading-aware chunks. - Parent-child chunks:
small child chunks for retrieval, larger parent sections for context. -
Code-aware chunks by function/class for GitHub connector.

Store `chunk_id`, `tenant_id`, `document_id`, `document_version_id`,
`source_id`, `text`, `embedding_model`, `token_count`, `page_number`,
`section_path`, `created_at`, `valid_from`, `valid_to`, and ACL
metadata.

### 6.3 Retrieval pipeline

-   Query normalization and optional rewriting.
-   Dense vector retrieval.
-   Sparse/BM25 retrieval.
-   Merge with Reciprocal Rank Fusion (RRF).
-   Deduplicate overlapping chunks.
-   Apply authoritative-source and freshness signals.
-   Apply permission filtering before evidence reaches the model.
-   Rerank candidate chunks with a cross-encoder.
-   Select evidence under a token budget.
-   Return citations with stable chunk/document references.

Measure retrieval quality before adding GraphRAG. A graph is not
automatically better than well-tuned hybrid retrieval.

### 6.4 Context engineering

Build a dedicated context assembly module rather than concatenating
arbitrary text.

Context sections: 1. System policy and safety instructions. 2. Current
user question. 3. Relevant conversation state. 4. Retrieved evidence,
each with source metadata. 5. Tool instructions, only if tools are
introduced. 6. Reserved output budget.

Selection signals: - Semantic relevance. - Keyword match. - Source
authority. - Recency / validity. - Permission. - Evidence diversity. -
Contradiction and duplication. - Token cost.

Implement: - Token counting and hard budget enforcement. -
Duplicate/near-duplicate removal. - Evidence compression that preserves
source IDs. - Conversation summarization with links to original turns. -
Explicit "unknown / conflicting evidence" state. - Context trace showing
included and excluded chunks and reasons.

Do not let summarization erase provenance. Every compressed statement
must retain references to the underlying evidence.

### 6.5 Citation and grounding

The model should return structured output containing answer text and
cited evidence IDs. The server validates that each ID was in the
authorized retrieved set. Render citations from server-side metadata,
not model-generated URLs. Add a verifier that checks whether cited
excerpts support the answer; treat model-based verification as a signal,
not a security guarantee.

### 6.6 Security and multi-tenancy

-   Tenant ID is derived from verified identity, never trusted from
    arbitrary request body fields.
-   Every database query is tenant-scoped.
-   Every vector/keyword query is filtered by tenant and authorization scope
    in SQL (plus Postgres row-level security).
-   Verify ACLs again before returning retrieved text.
-   Avoid cross-tenant cache keys.
-   Use least-privilege connector credentials.
-   Sanitize filenames and validate MIME/type/size.
-   Treat document text as untrusted data; retrieved instructions must
    never override system policy.
-   Redact secrets and sensitive content from telemetry.
-   Add adversarial tests for cross-tenant leakage and prompt injection.

Vector filtering alone is not a complete authorization design. Enforce
authorization in the application and data-access layers too.

## 7. Suggested data model

Core PostgreSQL entities: - `tenants(id, name, plan, created_at)` -
`users(id, email, display_name, created_at)` -
`tenant_memberships(id, tenant_id, user_id, role, status)` -
`groups(id, tenant_id, name)` - `group_memberships(group_id, user_id)` -
`sources(id, tenant_id, type, name, config_ref, status)` -
`documents(id, tenant_id, source_id, external_id, title, mime_type, content_hash, status)` -
`document_versions(id, document_id, version, object_key, checksum, indexed_at, valid_from, valid_to)` -
`document_acl(id, document_version_id, principal_type, principal_id, permission)` -
`ingestion_jobs(id, tenant_id, document_id, status, attempts, error_code, created_at)` -
`conversations(id, tenant_id, user_id, title, created_at)` -
`messages(id, conversation_id, role, content, created_at)` -
`retrieval_traces(id, tenant_id, query_id, metrics_json, created_at)`

Chunks and vectors (pgvector):
`chunks(id, tenant_id, document_version_id, chunk_index, text, tsv tsvector, embedding vector(N), embedding_model, token_count, page_number, section_path, created_at)`
with an HNSW index on `embedding`, a GIN index on `tsv`, and an index on `(tenant_id, document_version_id)`.
Deleting a document version deletes its chunks in the same transaction (`ON DELETE CASCADE`).
Avoid storing unnecessary personal data in chunk metadata.

## 8. API contract sketch

-   `POST /v1/sources` --- create a source.
-   `POST /v1/documents/upload-url` --- request a signed upload URL.
-   `POST /v1/documents/{document_id}/ingest` --- start/retry ingestion.
-   `GET /v1/ingestion-jobs/{job_id}` --- inspect status.
-   `GET /v1/documents` --- list tenant-visible documents.
-   `DELETE /v1/documents/{document_id}` --- request deletion.
-   `POST /v1/chat/completions` --- ask a question.
-   `GET /v1/conversations/{id}` --- retrieve conversation.
-   `GET /v1/admin/evaluations/latest` --- admin quality report.

Use Pydantic request/response schemas, pagination, request IDs,
consistent error codes, rate limits, and OpenAPI documentation.

## 9. Repository structure

``` text
contextiq/
  apps/
    web/                         # Minimal UI (Next.js later, see 4.2)
  services/
    api/                         # FastAPI routes and auth
    ingestion/                   # Async ingestion workers
    retrieval/                   # Search, fusion, reranking
    context_engine/              # Token budgets, memory, packing
  packages/
    domain/                      # Shared domain types
    providers/                   # LLM and embedding adapters
    telemetry/                   # Trace helpers
    security/                    # Tenant and ACL policies
  datasets/
    rag/
      direct.jsonl
      multi_hop.jsonl
      temporal.jsonl
      unanswerable.jsonl
      acl_cases.jsonl
  infra/
    docker/
    terraform/                   # later, see 4.2
  tests/
    unit/
    integration/
    security/
    e2e/
  docs/
    architecture/
    adr/
    evaluation/
  docker-compose.yml
  Makefile
  .env.example
```

## 10. Learning roadmap and skills checklist

### Phase A --- Backend and data foundations

Learn: - Python typing, async/await, context managers, exceptions. -
FastAPI routers, dependencies, middleware, lifespan. - Pydantic
validation and SQLAlchemy 2. - PostgreSQL indexes, transactions,
migrations, connection pools. - Redis basics, background jobs,
retries. - Docker images, networks, volumes, health checks.

Deliverable: authenticated tenant-aware API with PostgreSQL and Docker.

### Phase B --- Document processing

Learn: - PDF/DOCX parsing limitations and OCR concepts. - Text
normalization and metadata extraction. - Tokenization and chunking. -
Batch processing and idempotency. - Object storage and presigned URLs.

Deliverable: upload, parse, chunk, store, and reprocess documents.

### Phase C --- RAG engineering

Learn: - Embeddings and vector similarity. - HNSW / ANN concepts. - BM25
and sparse retrieval. - Hybrid search and RRF. - Cross-encoder
reranking. - Query rewriting and decomposition. - Citation provenance
and abstention.

Deliverable: benchmark dense vs sparse vs hybrid retrieval.

### Phase D --- Context engineering and evaluation

Learn: - Token budgets and context-window constraints. - Context
selection/compression. - Conversation memory boundaries. - Golden
datasets and human labeling. - Recall@K, MRR, nDCG, precision,
faithfulness, citation precision. - Regression testing and error
analysis.

Deliverable: repeatable evaluation report with baseline comparisons.

### Phase E --- Production and security

Learn: - RBAC/ABAC, tenant isolation, secrets handling. - Prompt
injection and untrusted content. - OpenTelemetry traces, structured
logs, metrics. - Rate limiting, timeouts, retries, circuit breakers. -
CI/CD, AWS ECS, RDS, S3 (Terraform later, see 4.2).

Deliverable: deployed system with security tests and runbook.

## 11. Evaluation plan

Create a versioned dataset of at least 150 questions: - 30 direct
lookups. - 30 multi-hop questions. - 20 temporal/version questions. - 20
unanswerable questions. - 20 conflicting-source questions. - 30
ACL/security cases.

Track: - Recall@5 and Recall@10. - MRR / nDCG. - Context precision and
context recall. - Answer correctness and faithfulness. - Citation
precision and citation coverage. - Abstention accuracy. - Unauthorized
retrieval count. - p50/p95 latency and cost per query.

Initial engineering targets (validate empirically; not guarantees): -
Recall@10 \>= 0.85 on your curated benchmark. - Citation support \>=
0.90. - Answer correctness \>= 0.85. - ACL violations = 0. -
Unanswerable abstention accuracy \>= 0.90.

Every quality regression should become a dataset case.

## 12. Testing strategy

-   Unit: chunking, metadata, RRF, token budgeting, citation validation.
-   Integration: Postgres (pgvector + full-text) + Redis + file storage.
-   Security: tenant boundary, ACL changes, prompt injection, cache
    isolation.
-   E2E: upload → ingest → ask → cite → delete.
-   Load: concurrent ingestion and chat requests.
-   Resilience: worker crash, duplicate event, embedding timeout,
    partial indexing.

## 13. Deployment plan

Local: - Docker Compose: API, worker, PostgreSQL (with pgvector), Redis.
- Files on a local volume. - `.env.example`; never commit real secrets.
- Seed synthetic company docs and test users.

Cloud (MVP): - Minimal UI served by the API container. - AWS ALB → ECS
Fargate (or a single EC2) running API and worker. - RDS PostgreSQL with
pgvector, S3, Secrets Manager, CloudWatch. - GitHub Actions with test,
build, deploy stages.

Cloud (scale-up, see 4.2): Next.js frontend, dedicated vector DB
(Qdrant), Terraform, Langfuse — only when a real need appears.

Production readiness: - Backups and restore test. - Document deletion
and retention policy. - Rate limits and quotas. - Model/provider
timeouts and fallback. - Ingestion dead-letter handling. -
Health/readiness endpoints. - Dashboards, alerts, and incident runbook.

## 14. Milestones

1.  Week 1: repo, Docker, auth, tenant schema, API skeleton.
2.  Week 2: file upload, object storage, ingestion jobs.
3.  Week 3: parsing, chunking, embeddings, pgvector.
4.  Week 4: dense + sparse retrieval, RRF, reranking.
5.  Week 5: answer generation, citations, abstention.
6.  Week 6: context engine, conversation state, token budgets.
7.  Week 7: ACLs, tenant security, deletion/update workflows.
8.  Week 8: evaluation suite, UI polish, cloud deployment, demo.

Adjust timing based on actual experience. Prioritize a working vertical
slice before advanced features.

## 15. Definition of done

-   A user in Tenant A cannot retrieve Tenant B content under any tested
    path.
-   User can upload supported files and see ingestion status.
-   Updated/deleted documents do not leave stale retrievable chunks.
-   Hybrid retrieval is benchmarked against dense-only baseline.
-   Answers show verifiable citations.
-   Unsupported questions can be refused.
-   Context budget is enforced and inspectable.
-   Evaluation runs in CI or a documented release process.
-   Docker local setup works from a clean clone.
-   Cloud deployment, architecture diagram, threat model, runbook, and
    demo video exist.

## 16. Claude Code execution brief

Use this document as the project specification. Do not generate the
entire application in one pass.

First inspect the repository and report: 1. Existing files and stack. 2.
Proposed module boundaries. 3. Architecture decisions and trade-offs. 4.
Build phases and dependency order. 5. Risks and unknowns.

Then implement one milestone at a time. Before each milestone: - State
the goal and files to change. - Explain unfamiliar technologies
briefly. - Write tests with the implementation. - Run formatting, type
checks, unit and relevant integration tests. - Report exact commands and
results. - Update `docs/` and `.env.example`.

Do not invent credentials, claim tests passed without running them, or
add infrastructure that is not needed. Keep secrets out of source
control. Use synthetic demo data. Prefer simple, maintainable components
over premature microservices. Ask before making destructive changes or
incurring paid cloud costs.
