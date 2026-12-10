"""Application settings, loaded from environment variables (and a local .env file in dev).

Pydantic Settings reads each field from an env var with the same name (case-insensitive),
validates the type, and fails fast at startup if something required is missing.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "dev"
    log_level: str = "INFO"
    database_url: str  # required: postgresql+asyncpg://user:pass@host:5432/db

    @field_validator("database_url")
    @classmethod
    def _asyncpg_driver(cls, v: str) -> str:
        """Hosting platforms (Render, Heroku, RDS consoles) hand out postgres:// or postgresql:// URLs; SQLAlchemy needs
        the async driver named explicitly."""
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+asyncpg://" + v[len(prefix) :]
        return v

    # Uploaded files (local-disk storage backend). Inside Docker this is a named volume.
    data_dir: Path = Path("./data")
    max_upload_mb: int = 25

    # Embeddings. "fastembed" runs a small ONNX model locally (no API key, no cost).
    # "fake" is a deterministic hash-based provider for fast tests.
    embedding_provider: Literal["fastembed", "fake"] = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384  # must match the model AND the vector(N) column in the migration

    # Reranker (cross-encoder). Same provider switch as embeddings.
    reranker_provider: Literal["fastembed", "fake"] = "fastembed"
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"

    # Chunking defaults (tokens). Tuned/compared in Milestone 3.
    chunk_size_tokens: int = 400
    chunk_overlap_tokens: int = 60

    # Worker
    worker_poll_seconds: float = 2.0
    # Run the job worker inside the API process (one container: Render's free plan has no background workers).
    # Fine for a demo; in production run `python -m app.worker` separately so indexing can't slow down answers.
    embedded_worker: bool = False
    job_lease_seconds: int = 600  # a job 'processing' longer than this is presumed orphaned (worker died) → requeued

    # Redis (cache, shared rate limits, token budgets). Empty → disabled (fail open). `fake://` → in-memory (tests).
    redis_url: str = "redis://localhost:6379/0"
    answer_cache_ttl_seconds: int = 3600  # also bounds staleness if a corpus-version bump is lost while Redis is down
    tenant_daily_token_budget: int = 0  # LLM tokens per tenant per UTC day; 0 = unlimited

    # Ops
    json_logs: bool = True
    # ONNX intra-op threads for the embedder/reranker. None = one per core the machine reports, which oversubscribes
    # a container limited to a fraction of a CPU (Render free: 0.1 CPU). Set 1–2 there.
    model_threads: int | None = None
    # Chunks per ONNX call when indexing. Peak memory grows with it: chunks are ~500 model tokens, and attention
    # alone is batch × 12 heads × 512² floats (≈ 400 MB at 32). 32 is fastest on a laptop; lower it in small containers.
    embed_batch_size: int = 32
    # pgvector ≥ 0.8: keep scanning the HNSW index until enough rows pass the tenant/ACL filter (note 11). Empty to
    # skip on a server with an older pgvector (filtered queries may then return fewer than top_k candidates).
    hnsw_iterative_scan: str = "strict_order"
    # Tracing (M7, note 12): off | console | otlp. OTLP = OpenTelemetry's wire protocol; the endpoint is the collector's
    # base URL (Jaeger in docker-compose accepts OTLP/HTTP on :4318, UI on :16686).
    tracing: Literal["off", "console", "otlp"] = "off"
    otel_exporter_otlp_endpoint: str = "http://localhost:4318"
    otel_service_name: str = "contextiq-api"
    rate_limit_per_minute: int = 120  # per API key, all endpoints
    ask_rate_limit_per_minute: int = 20  # per API key, /ask only (LLM cost)

    # LLM for answer generation. Keys are read only for the selected provider.
    #   groq      free tier, fast, OpenAI-compatible (GROQ_API_KEY)
    #   gemini    free tier via Google's OpenAI-compatible endpoint (GEMINI_API_KEY)
    #   ollama    local models, no key (LLM_BASE_URL defaults to http://localhost:11434/v1)
    #   anthropic Claude via the official SDK (ANTHROPIC_API_KEY); default model claude-haiku-5-5
    #   openai_compat any other OpenAI-style endpoint (LLM_BASE_URL + LLM_API_KEY + LLM_MODEL)
    #   fake      deterministic, offline (tests)
    llm_provider: Literal["groq", "gemini", "ollama", "anthropic", "openai_compat", "fake"] = "groq"
    llm_model: str | None = None  # provider default when unset
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    groq_api_key: str | None = None
    gemini_api_key: str | None = None
    anthropic_api_key: str | None = None
    llm_input_usd_per_m: float | None = None  # price per 1M input tokens, for cost-per-query; None = unknown/free
    llm_output_usd_per_m: float | None = None

    # Retrieval
    rerank_enabled: bool = False  # measured on the 130-doc corpus: MiniLM rerank lowered recall and added ~500 ms
    max_chunks_per_document: int = 3  # context diversity: a 78-chunk handbook must not crowd out other sources
    # Second retrieval pass keyed on the best answer sentence: finds other sources stating the same fact, so the
    # model can see when they disagree (app/retrieval/corroborate.py, note 08). Costs a cross-encoder pass over
    # short sentences + one hybrid search; no LLM call.
    corroboration_enabled: bool = True
    # Multi-part questions (M6, app/generation/planner.py, note 14). A regex gate flags questions that ask several
    # things ("… and what …", "compare …", "longer than …"). For those only:
    #   multi_part_rerank  re-order the candidates with the cross-encoder, so the passage for each part can reach
    #                      the evidence (no LLM; one rerank pass ≈ 230 ms p50 on a laptop, far more at 0.1 CPU)
    #   query_planner      off | auto (an LLM splits flagged questions into sub-queries, each searched, merged)
    #                      | always (every question goes to the planner; for experiments)
    # Measured (47 flagged golden questions, 2026-12-10): rerank correctness 0.830 → 0.883, fact recall 0.864 → 0.955,
    # +189 ms p50 prepare; the planner on top: same 0.883, +2.5 s p50, ~240 tokens/question → off by default.
    multi_part_rerank: bool = True
    query_planner: Literal["off", "auto", "always"] = "off"
    planner_max_queries: int = 3

    # Generation / context engineering
    max_context_tokens: int = 3000  # evidence budget handed to the model
    # Includes reasoning tokens on reasoning models: gpt-oss-120b truncated 1/40 answers at 600 (eval slice 1).
    max_answer_tokens: int = 1500
    # Weak-evidence gate. Score semantics depend on the last scoring stage: RRF fusion scores (~0.01–0.035) when
    # rerank is off, cross-encoder logits when on. 0.0 disables the gate for RRF (all positive); tune in M5.
    abstain_min_score: float = 0.0

    # Evaluation (M5): the judge model should differ from the answering model to limit self-grading bias.
    judge_provider: Literal["groq", "gemini", "ollama", "anthropic", "openai_compat", "fake"] | None = None
    judge_model: str | None = None


@lru_cache
def get_settings() -> Settings:
    """Build Settings once and reuse it (lru_cache makes this a cheap singleton)."""
    return Settings()
