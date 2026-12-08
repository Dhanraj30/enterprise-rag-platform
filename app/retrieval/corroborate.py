"""Claim-anchored corroboration: a second retrieval pass that looks for *other sources stating the same fact*.

Why (note 08): top-k retrieval answers "which chunks are most similar to the question?". To notice that two
documents disagree, the model needs a different set: every chunk that states the fact the answer rests on. Those
are often not similar to the *question* — "When do I hand over the pager?" does not look like "The on-call handover
is on Monday at 09:30 IST" in the charter — but they are very similar to the *answer sentence*.

So, after the first pass:
1. Anchor: split the strongest chunks into sentences and let the cross-encoder pick the one that best answers the
   question. Candidates come from the top ranks of *each* retriever (dense, keyword, exact), not just the fused
   list, because RRF buries a chunk that only one retriever ranks highly. Questions ("…?") and template sentences
   that repeat across documents with only digits changed ("Meeting held on Monday 2026-02-09…") are skipped.
   If even the best sentence does not score above MIN_ANCHOR_SCORE, there is no clear claim to check: stop.
2. Second pass: search with the anchor sentence. Keep a chunk only if BOTH dense and keyword search return it
   (two independent retrievers agreeing is the precision filter) and it comes from a document that is not
   already among the first-pass top chunks — the point is *other sources*. (Measured: also allowing new sections
   of documents already present doubled the chunks added and cost multi-hop recall, for no conflict gain.)
3. Context assembly reserves up to 3 slots for these chunks (unused slots go back to the first pass).

This is pseudo-relevance feedback (Rocchio / RM3 in classic IR) aimed at a claim instead of a topic. No LLM call:
one cross-encoder pass over short sentences + one extra hybrid search (measured in note 08).
"""

import asyncio
import re
import time
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from app import tracing
from app.auth import TenantContext
from app.embeddings import EmbeddingProvider
from app.rerank import Reranker
from app.retrieval.base import Candidate
from app.retrieval.dense import dense_search
from app.retrieval.keyword import keyword_search

ANCHOR_POOL_RANK = 8  # sentences come from chunks ranked ≤ 8 by any single retriever
MIN_ANCHOR_SCORE = 0.0  # cross-encoder logit must be > this; otherwise the best sentence is not an answer
SECOND_PASS_K = 8  # per retriever, in the second pass
MAX_CANDIDATES = 5  # returned; context assembly reserves at most 3 slots (near-duplicates may drop some)

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_DIGITS = re.compile(r"\d+")


@dataclass
class Corroboration:
    anchor: str | None = None
    anchor_score: float | None = None
    added: list[Candidate] = field(default_factory=list)
    skipped_reason: str | None = None  # why nothing was added, for the trace
    ms: float = 0.0


def _body(c: Candidate) -> str:
    """Chunk text without the section-path header the chunker prepends (it is not a claim)."""
    if c.section_path and c.text.startswith(c.section_path):
        return c.text[len(c.section_path) :].lstrip()
    return c.text


def anchor_sentences(hits: list[Candidate], pool_rank: int = ANCHOR_POOL_RANK) -> list[str]:
    pool = [h for h in hits if h.retriever_ranks and min(h.retriever_ranks.values()) <= pool_rank]
    raw: list[tuple[str, Candidate]] = []
    for h in pool:
        for s in _SENTENCE_SPLIT.split(_body(h)):
            s = s.strip(" ·•-*\t")
            if 25 <= len(s) <= 300 and not s.endswith("?"):
                raw.append((s, h))
    docs_per_template: dict[str, set] = {}
    for s, h in raw:
        docs_per_template.setdefault(_DIGITS.sub("#", s.lower()), set()).add(h.document_id)
    out: list[str] = []
    for s, _ in raw:
        if len(docs_per_template[_DIGITS.sub("#", s.lower())]) >= 2:
            continue  # same sentence in several documents with only numbers changed → template boilerplate
        if s not in out:
            out.append(s)
    return out


async def corroborate(
    session: AsyncSession,
    tenant: TenantContext,
    question: str,
    hits: list[Candidate],
    *,
    embedder: EmbeddingProvider,
    reranker: Reranker,
    first_pass_top: int,
    max_added: int = MAX_CANDIDATES,
) -> Corroboration:
    t0 = time.perf_counter()
    result = Corroboration()
    sentences = anchor_sentences(hits)
    if not sentences:
        result.skipped_reason = "no candidate sentences"
        return result
    with tracing.span("corroborate.pick_anchor", sentences=len(sentences)):  # cross-encoder over answer sentences
        scores = await asyncio.to_thread(reranker.score, question, sentences)
    best = max(range(len(sentences)), key=lambda i: scores[i])
    result.anchor, result.anchor_score = sentences[best], float(scores[best])
    if result.anchor_score <= MIN_ANCHOR_SCORE:
        result.skipped_reason = "no sentence clearly answers the question"
        result.ms = (time.perf_counter() - t0) * 1000
        tracing.set_attrs(skipped_reason=result.skipped_reason)
        return result

    with tracing.span("corroborate.search", k=SECOND_PASS_K):
        anchor_vec = await asyncio.to_thread(embedder.embed_query, result.anchor)
        dense = await dense_search(session, tenant, anchor_vec, SECOND_PASS_K)
        keyword = await keyword_search(session, tenant, result.anchor, SECOND_PASS_K)
    keyword_ids = {c.chunk_id for c in keyword}
    docs = {h.document_id for h in hits[:first_pass_top]}  # sources the model will already see
    for c in dense:  # dense order: closest to the anchor sentence first
        if c.chunk_id not in keyword_ids or c.document_id in docs:
            continue
        c.retriever_ranks = {"corroboration": len(result.added) + 1}
        result.added.append(c)
        docs.add(c.document_id)
        if len(result.added) >= max_added:
            break
    if not result.added:
        result.skipped_reason = "no other source states this"
    result.ms = (time.perf_counter() - t0) * 1000
    tracing.set_attrs(skipped_reason=result.skipped_reason)
    return result
