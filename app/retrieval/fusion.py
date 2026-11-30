"""Reciprocal Rank Fusion (RRF).

Dense scores (cosine ~0.4–0.9) and keyword scores (ts_rank ~0.01–1.0) live on different scales, so adding
them is meaningless. RRF ignores scores and uses only *ranks*:

    rrf(chunk) = Σ over retrievers that returned it of 1 / (k + rank)

with k = 60 (the constant from the original paper; it dampens the advantage of being rank 1 vs rank 2).
A chunk found by both retrievers gets two terms and rises; a chunk found by only one still survives.
No tuning, no normalisation, robust: the standard first choice for hybrid search.
"""

from collections import defaultdict
from uuid import UUID

from app.retrieval.base import Candidate

RRF_K = 60


def rrf_fuse(*ranked_lists: list[Candidate], k: int = RRF_K) -> list[Candidate]:
    scores: dict[UUID, float] = defaultdict(float)
    merged: dict[UUID, Candidate] = {}
    for candidates in ranked_lists:
        for rank, cand in enumerate(candidates, 1):
            scores[cand.chunk_id] += 1.0 / (k + rank)
            if cand.chunk_id in merged:
                merged[cand.chunk_id].retriever_ranks.update(cand.retriever_ranks)
            else:
                merged[cand.chunk_id] = Candidate(**{**cand.__dict__, "retriever_ranks": dict(cand.retriever_ranks)})
    out = list(merged.values())
    for cand in out:
        cand.score = scores[cand.chunk_id]
    out.sort(key=lambda c: c.score, reverse=True)
    return out
