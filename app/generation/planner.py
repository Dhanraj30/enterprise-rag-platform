"""Multi-part questions (Milestone 6, note 14): a regex gate, and an LLM query planner.

"Which topic does the telemetry consumer read, and what incident hit it in April?" asks two things. One search for
the whole sentence ranks chunks that match the dominant half, and the passage the other half needs can miss the
evidence slots: the model then answers part 1 and says "the evidence does not mention" part 2. Measured on the
golden set (2026-12-08): 5 of the 11 multi-hop questions that lost points had exactly this cause.

- The gate (regex, no LLM) flags 22 of 25 multi-hop golden questions and 25 of the other 125. Flagged questions get
  a cross-encoder rerank (generation/service.py, MULTI_PART_RERANK) and, if QUERY_PLANNER is on, a planner call.
- The planner rewrites the question into a few self-contained search queries; each gets its own retrieval and the
  lists are interleaved so every part is represented.
- Measured A/B (47 flagged questions, Gemini answers, Groq judge, 2026-12-10): correctness 0.830 → 0.883 with the
  rerank alone, 0.883 with rerank + planner; the planner added +2.5 s p50 and ~240 tokens per question for one more
  question with every needed fact (21 vs 20 of 22). So QUERY_PLANNER defaults to off; it stays for experiments.
- Safety: the planner sees the user's question, never document text, so a poisoned document cannot steer what we
  search for, and every query goes through the same tenant + ACL-filtered retrieval.
- Failure: any planner error (provider down, unparseable output) → no sub-queries. Planning can make an answer
  better, never make a request fail.
"""

import logging
import re
import time
from dataclasses import dataclass, field
from uuid import UUID

from app import tracing
from app.generation.prompts import PLANNER_SYSTEM
from app.llm import LLMError, LLMProvider, parse_model_json, traced_complete
from app.retrieval.base import Candidate

log = logging.getLogger(__name__)

_QW = r"(what|which|when|who|whom|where|why|how|is|are|was|were|does|do|did|can|could|must|should|will|would)"

# Named, so a decision is explainable (same idea as the injection patterns, note 10).
MULTI_PART_SIGNALS: dict[str, re.Pattern[str]] = {
    # "… and what incident hit it", "… and at what rate"
    "and_question": re.compile(rf"\band\s+(?:(?:at|in|on|for|by|to|with|from)\s+)?{_QW}\b", re.I),
    # "the Feb outage was a Sev1 - how soon …" (not commas: "Per the handbook, what …" is one question)
    "dash_question": re.compile(rf"\S\s+[-–—;]\s+{_QW}\b", re.I),
    "compare": re.compile(r"\b(compare[ds]?|comparison|versus|vs\.?|difference between|differ|relative to)\b", re.I),
    # "How much more battery life does the Pick-2 have than Pick-1" (not "worth more than 5k rupees")
    "comparative_than": re.compile(
        r"\b(more|less|fewer|longer|shorter|higher|lower|bigger|smaller|faster|slower|extra|older|newer)\b"
        r"[^?]{0,60}\b(than|compared (with|to))\s+(?![\d₹$]|rs\b)",
        re.I,
    ),
    "two_questions": re.compile(r"\?[^?]+\?"),
}


@dataclass
class QueryPlan:
    """What the planner decided. `queries` are the extra searches (empty = search the question only)."""

    signals: list[str] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)
    reranked: bool = False  # the question's own candidates got a cross-encoder pass (MULTI_PART_RERANK)
    input_tokens: int = 0
    output_tokens: int = 0
    ms: float = 0.0
    error: str | None = None


def multi_part_signals(question: str) -> list[str]:
    """Names of the multi-part patterns the question matches (empty = looks like one question)."""
    return [name for name, rx in MULTI_PART_SIGNALS.items() if rx.search(question)]


def _norm(q: str) -> str:
    return " ".join(re.findall(r"\w+", q.lower()))


def parse_plan(text: str, question: str, max_queries: int) -> list[str]:
    """The planner's JSON → validated sub-queries. Drops empties, over-long strings, duplicates and the question
    itself (it is always searched anyway). Raises ValueError if the output is not the expected JSON."""
    parsed = parse_model_json(text)
    if parsed is None or not isinstance(parsed.get("queries"), list):
        raise ValueError("planner output is not {'queries': [...]}")
    seen = {_norm(question)}
    out: list[str] = []
    for q in parsed["queries"]:
        if not isinstance(q, str):
            continue
        q = " ".join(q.split())[:200]
        if not q or _norm(q) in seen:
            continue
        seen.add(_norm(q))
        out.append(q)
    return out[:max_queries] if len(out) > 1 else []  # one rewritten query is not a split: keep the original search


async def plan_queries(
    llm: LLMProvider, question: str, *, mode: str = "auto", max_queries: int = 3, max_tokens: int = 600
) -> QueryPlan:
    """mode: off (never plan) · auto (plan when the gate fires) · always (plan every question)."""
    plan = QueryPlan(signals=multi_part_signals(question))
    if mode == "off" or (mode == "auto" and not plan.signals):
        return plan
    t0 = time.perf_counter()
    with tracing.span("rag.plan", signals=len(plan.signals)) as sp:
        try:
            r = await traced_complete(llm, PLANNER_SYSTEM, f"Question: {question.strip()}", max_tokens=max_tokens)
            plan.input_tokens, plan.output_tokens = r.input_tokens, r.output_tokens
            plan.queries = parse_plan(r.text, question, max_queries)
        except (LLMError, ValueError) as e:
            plan.error = type(e).__name__
            log.warning("query planner failed (%s); searching the question only", plan.error)
        sp.set_attributes({"queries": len(plan.queries), "error": plan.error or ""})
    plan.ms = round((time.perf_counter() - t0) * 1000, 1)
    return plan


def merge_interleaved(original: list[Candidate], sub_lists: list[list[Candidate]]) -> list[Candidate]:
    """One ranked list from the original search and the sub-query searches: round-robin by rank (original #1,
    sub-query 1 #1, sub-query 2 #1, original #2, …), skipping chunks already taken. Context assembly cuts the list
    to top_k, so every part of the question gets a passage near the top.

    Measured on the 25 multi-hop questions (needed facts in the prompt, of 50; note 14): interleave 45, reserved
    slots per sub-query 45, RRF fusion of the lists 43 (baseline 44). RRF rewards chunks that several lists agree
    on: plausibly the dominant part again. With reranked sub-queries: interleave 49, reserved slots 48, RRF 47.
    """
    seen: set[UUID] = set()
    out: list[Candidate] = []
    lists = [original, *sub_lists]
    for rank in range(max(len(hits) for hits in lists)):
        for hits in lists:
            if rank < len(hits) and hits[rank].chunk_id not in seen:
                seen.add(hits[rank].chunk_id)
                out.append(hits[rank])
    return out
