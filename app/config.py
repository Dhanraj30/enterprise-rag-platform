"""Application settings, loaded from environment variables (and a local .env file in dev).

Pydantic Settings reads each field from an env var with the same name (case-insensitive),
validates the type, and fails fast at startup if something required is missing.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "dev"
    log_level: str = "INFO"
    database_url: str  # required: postgresql+asyncpg://user:pass@host:5432/db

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


@lru_cache
def get_settings() -> Settings:
    """Build Settings once and reuse it (lru_cache makes this a cheap singleton)."""
    return Settings()
