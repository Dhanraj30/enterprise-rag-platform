"""Cross-encoder reranking behind one interface.

A bi-encoder (our embedding model) embeds query and passage *separately*, so it can only compare them with
a dot product. A cross-encoder reads query and passage *together* and outputs a relevance score. It is far
more accurate and far slower (one forward pass per pair), which is why it runs only on the top-N candidates
the cheap retrievers already found.
"""

import re
from functools import lru_cache
from typing import Protocol

from app.config import get_settings

_WORD = re.compile(r"[a-z0-9]+")


class Reranker(Protocol):
    def score(self, query: str, texts: list[str]) -> list[float]: ...


class FastEmbedReranker:
    def __init__(self, model_name: str, threads: int | None = None) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self._model = TextCrossEncoder(model_name=model_name, threads=threads)

    def score(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        return [float(s) for s in self._model.rerank(query, texts, batch_size=16)]


class FakeReranker:
    """Jaccard word overlap. Deterministic, order-independent, good enough to test plumbing."""

    def score(self, query: str, texts: list[str]) -> list[float]:
        q = set(_WORD.findall(query.lower()))
        out: list[float] = []
        for t in texts:
            words = set(_WORD.findall(t.lower()))
            out.append(len(q & words) / len(q | words) if q | words else 0.0)
        return out


@lru_cache
def get_reranker() -> Reranker:
    s = get_settings()
    if s.reranker_provider == "fake":
        return FakeReranker()
    return FastEmbedReranker(model_name=s.reranker_model, threads=s.model_threads)
