"""Embedding providers behind one interface.

- FastEmbedProvider: BAAI/bge-small-en-v1.5 (384 dims) via fastembed, an ONNX runtime wrapper. Runs on CPU,
  downloads ~130 MB once, no API key, no per-token cost. BGE models expect a short instruction prefix on
  *queries* (not passages); fastembed's `query_embed` adds it.
- FakeEmbeddingProvider: deterministic hashed bag-of-words. Texts that share words get similar vectors, which
  is enough for tests to check "the right document comes back" in milliseconds and without a model download.

Both are synchronous and CPU-bound; callers in async code wrap them in `asyncio.to_thread`.
"""

import hashlib
import math
import re
from functools import lru_cache
from typing import Protocol

from app.config import get_settings

_WORD = re.compile(r"[a-z0-9]+")


class EmbeddingProvider(Protocol):
    dim: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class FastEmbedProvider:
    def __init__(self, model_name: str, dim: int, threads: int | None = None, batch_size: int = 32) -> None:
        from fastembed import TextEmbedding  # imported lazily: heavy, and tests never need it

        self.dim = dim
        self.batch_size = batch_size
        self._model = TextEmbedding(model_name=model_name, threads=threads)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._model.embed(texts, batch_size=self.batch_size)]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._model.query_embed(text))).tolist()


class FakeEmbeddingProvider:
    def __init__(self, dim: int) -> None:
        self.dim = dim

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for word in _WORD.findall(text.lower()):
            h = int.from_bytes(hashlib.blake2b(word.encode(), digest_size=4).digest(), "big")
            vec[h % self.dim] += 1.0
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


@lru_cache
def get_embedding_provider() -> EmbeddingProvider:
    s = get_settings()
    if s.embedding_provider == "fake":
        return FakeEmbeddingProvider(dim=s.embedding_dim)
    return FastEmbedProvider(
        model_name=s.embedding_model, dim=s.embedding_dim, threads=s.model_threads, batch_size=s.embed_batch_size
    )
