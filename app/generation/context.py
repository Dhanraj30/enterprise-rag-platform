"""Context assembly (spec 6.4): decide *which* retrieved chunks the model sees, within a token budget, and keep a
trace of what was excluded and why.

Rules, in order:
1. Keep ranked order (the reranker already sorted by relevance).
2. Drop near-duplicates: same document + section, or ≥ 80 % word overlap with an included chunk.
3. Stop at `max_items` chunks or when the next chunk would exceed `max_tokens`.
Each included chunk gets a stable number [n] that the model must cite; the server maps [n] back to chunk ids.
"""

import re
from dataclasses import dataclass, field
from uuid import UUID

from app.ingestion.chunking import count_tokens
from app.retrieval.base import Candidate

_WORD = re.compile(r"[a-z0-9]+")


@dataclass
class Evidence:
    n: int
    chunk_id: UUID
    document_id: UUID
    document_title: str
    section_path: str | None
    page_number: int | None
    text: str
    score: float
    tokens: int


@dataclass
class Excluded:
    chunk_id: UUID
    document_title: str
    reason: str


@dataclass
class ContextTrace:
    included: list[Evidence] = field(default_factory=list)
    excluded: list[Excluded] = field(default_factory=list)
    budget_tokens: int = 0
    used_tokens: int = 0


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def _overlap(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def assemble(
    hits: list[Candidate], *, max_tokens: int, max_items: int = 8, max_per_document: int | None = None
) -> ContextTrace:
    trace = ContextTrace(budget_tokens=max_tokens)
    seen_sections: set[tuple[UUID, str | None]] = set()
    seen_words: list[set[str]] = []
    per_doc: dict[UUID, int] = {}

    for cand in hits:
        key = (cand.document_id, cand.section_path)
        words = _words(cand.text)
        if key in seen_sections:
            trace.excluded.append(Excluded(cand.chunk_id, cand.document_title, "duplicate section"))
            continue
        if max_per_document is not None and per_doc.get(cand.document_id, 0) >= max_per_document:
            trace.excluded.append(Excluded(cand.chunk_id, cand.document_title, f"max {max_per_document} per document"))
            continue
        if any(_overlap(words, w) >= 0.8 for w in seen_words):
            trace.excluded.append(Excluded(cand.chunk_id, cand.document_title, "near-duplicate text"))
            continue
        if len(trace.included) >= max_items:
            trace.excluded.append(Excluded(cand.chunk_id, cand.document_title, f"max_items {max_items}"))
            continue
        tokens = count_tokens(cand.text) + 24  # header line overhead
        if trace.used_tokens + tokens > max_tokens:
            trace.excluded.append(Excluded(cand.chunk_id, cand.document_title, "token budget"))
            continue
        trace.included.append(
            Evidence(
                n=len(trace.included) + 1,
                chunk_id=cand.chunk_id,
                document_id=cand.document_id,
                document_title=cand.document_title,
                section_path=cand.section_path,
                page_number=cand.page_number,
                text=cand.text,
                score=cand.score,
                tokens=tokens,
            )
        )
        trace.used_tokens += tokens
        seen_sections.add(key)
        seen_words.append(words)
        per_doc[cand.document_id] = per_doc.get(cand.document_id, 0) + 1
    return trace


def render_evidence(trace: ContextTrace) -> str:
    parts = []
    for e in trace.included:
        where = e.document_title
        if e.section_path:
            where += f" › {e.section_path}"
        if e.page_number:
            where += f" (p. {e.page_number})"
        parts.append(f"[{e.n}] {where}\n{e.text.strip()}")
    return "\n\n".join(parts)
