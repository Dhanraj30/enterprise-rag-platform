"""Conflict handling (note 08): document dates, number-aware dedupe, corroboration retrieval, validated conflicts."""

import json
from datetime import date
from uuid import UUID, uuid4

from httpx import AsyncClient
from sqlalchemy import select

from app import db, worker
from app.auth import TenantContext
from app.embeddings import get_embedding_provider
from app.generation.context import assemble, render_evidence
from app.generation.service import validate_conflicts, value_key
from app.ingestion.metadata import extract_content_date
from app.llm import FakeLLMProvider, get_llm_provider
from app.models import DocumentVersion, QueryLog, Role, Tenant
from app.rerank import get_reranker
from app.retrieval.base import Candidate
from app.retrieval.corroborate import anchor_sentences, corroborate
from app.retrieval.service import search
from tests.conftest import TenantFixture

HANDBOOK = (
    b"Classification: Internal\n\n# On-Call Handbook\n\nLast updated: 2026-03-14\nEffective: 2026-03-01\n\n"
    b"## Handover\n\nThe on-call handover takes place every Monday at 10:00 IST.\n"
)
CHARTER = (
    b"Classification: Internal\n\n# Fleet Team Charter\n\nLast updated: 2026-03-20\n\n"
    b"## On-call\n\nThe on-call handover is on Monday at 09:30 IST, led by the outgoing engineer.\n"
)
CAFETERIA = b"Classification: Internal\n\n# Cafeteria\n\nLunch is served from noon in the ground floor cafeteria.\n"


def cand(
    i: int,
    text: str,
    doc: int,
    section: str | None = None,
    when: date | None = None,
    ranks: dict[str, int] | None = None,
) -> Candidate:
    return Candidate(
        chunk_id=UUID(int=i),
        document_id=UUID(int=100 + doc),
        document_title=f"doc{doc}.md",
        section_path=section,
        page_number=None,
        text=text,
        score=1.0,
        retriever_ranks=ranks or {"dense": i},
        content_date=when,
        content_date_kind="updated" if when else None,
    )


# --- unit ---------------------------------------------------------------------------------------------------


def test_value_key_compares_meaning_not_wording() -> None:
    assert value_key("Monday 09:30 IST") == value_key("9:30 on Monday")
    assert value_key("24 days") == value_key("24 days per year")
    assert value_key("₹8,000 per week") == value_key("8000 / week")
    assert value_key("Monday 10:00 IST") != value_key("Monday 09:30 IST")
    assert value_key("Tuesday") != value_key("Wednesday")


def test_validate_conflicts_keeps_only_checkable_disagreements() -> None:
    trace = assemble(
        [cand(1, "Handover Monday 10:00 IST.", doc=1), cand(2, "Handover Monday 09:30 IST.", doc=2)],
        max_tokens=1000,
    )
    real = {"topic": "handover", "claims": [{"value": "10:00", "cite": 1}, {"value": "09:30", "cite": 2}]}
    same_value = {"topic": "x", "claims": [{"value": "24 days", "cite": 1}, {"value": "24 days per year", "cite": 2}]}
    one_doc = {"topic": "x", "claims": [{"value": "10:00", "cite": 1}, {"value": "09:30", "cite": 1}]}
    unseen = {"topic": "x", "claims": [{"value": "10:00", "cite": 1}, {"value": "09:30", "cite": 9}]}
    kept, dropped = validate_conflicts([real | {"resolved_by": 7}, same_value, one_doc, unseen, "junk"], trace)
    assert dropped == 4
    assert len(kept) == 1 and [c.n for c in kept[0].claims] == [1, 2]
    assert kept[0].resolved_by is None  # [7] was never in the evidence
    assert validate_conflicts(None, trace) == ([], 0)


def test_numbers_break_near_duplicates_and_newer_copy_wins() -> None:
    v1 = "The on-call allowance is 6,000 per week, paid with payroll in the following month for all rotation members."
    v2 = v1.replace("6,000", "8,000")
    trace = assemble([cand(1, v1, doc=1), cand(2, v2, doc=2)], max_tokens=1000)
    assert len(trace.included) == 2  # different numbers → different information, both kept

    old = cand(1, v1, doc=1, when=date(2024, 6, 1))
    new = cand(2, v1, doc=2, when=date(2026, 3, 1))  # same text, newer document (e.g. handbook v2)
    trace = assemble([old, new], max_tokens=1000)
    assert [e.document_id for e in trace.included] == [new.document_id]
    assert trace.included[0].n == 1
    assert ("doc1.md", "older near-duplicate") in [(x.document_title, x.reason) for x in trace.excluded]


def test_corroborating_chunks_get_reserved_slots_and_unused_slots_return() -> None:
    first = [cand(i, f"first pass chunk number {i} about topic {i * 7}", doc=i) for i in range(1, 7)]
    extra = [cand(50, "an independent source stating the same fact", doc=50)]
    trace = assemble(first, max_tokens=5000, max_items=4, corroborating=extra)
    assert [e.origin for e in trace.included] == ["retrieved"] * 3 + ["corroboration"]
    # a corroborating chunk that cannot be used (duplicate of an included one) gives its slot back
    dup = [cand(51, first[0].text, doc=51)]
    trace = assemble(first, max_tokens=5000, max_items=4, corroborating=dup)
    assert [e.origin for e in trace.included] == ["retrieved"] * 4


def test_anchor_sentences_skip_questions_templates_and_headers() -> None:
    hits = [
        cand(1, "Handbook > FAQ\n\nWhen is handover? The handover is on Monday at 10:00 IST.", 1, "Handbook > FAQ"),
        cand(2, "Meeting held on Monday 2026-02-09, 30 minutes, on video call.", 2),
        cand(3, "Meeting held on Monday 2026-03-16, 30 minutes, on video call.", 3),
        cand(4, "A sentence from a chunk no retriever ranked highly enough.", 4, ranks={"dense": 20}),
    ]
    assert anchor_sentences(hits) == ["The handover is on Monday at 10:00 IST."]


def test_extract_content_date_prefers_effective_then_updated_then_title() -> None:
    head = "On-Call Handbook\nLast updated: 2026-03-14\nEffective: 2026-03-01\n"
    assert extract_content_date(head, "oncall.md") == (date(2026, 3, 1), "effective")
    assert extract_content_date("Last updated: 2026-03-20", "charter.md") == (date(2026, 3, 20), "updated")
    assert extract_content_date("Attendees: Sana", "fleet-weekly-2026-06-29.pdf") == (date(2026, 6, 29), "dated")
    assert extract_content_date("x" * 2000 + "Effective: 2020-01-01", "notes.md") is None  # body dates ignored


def test_evidence_header_shows_the_document_date() -> None:
    trace = assemble(
        [cand(1, "Handover is Monday 10:00.", doc=1, section="Handbook", when=date(2026, 3, 14))], max_tokens=500
    )
    assert render_evidence(trace).startswith("[1] doc1.md › Handbook · updated 2026-03-14\n")


# --- integration ----------------------------------------------------------------------------------------------


async def seed(client: AsyncClient, t: dict[str, TenantFixture]) -> None:
    for name, data in [("oncall-handbook.md", HANDBOOK), ("fleet-charter.md", CHARTER), ("cafeteria.md", CAFETERIA)]:
        r = await client.post("/documents", headers=t["acme"].member, files={"file": (name, data, "text/markdown")})
        assert r.status_code == 201, r.text
    assert await worker.run_once() == 3


async def test_ingestion_stores_content_date(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    await seed(client, tenants)
    assert db.SessionLocal is not None
    async with db.SessionLocal() as session:
        rows = {(v.content_date, v.content_date_kind) for v in (await session.scalars(select(DocumentVersion))).all()}
    assert rows == {(date(2026, 3, 1), "effective"), (date(2026, 3, 20), "updated"), (None, None)}


async def test_corroboration_finds_the_other_source(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    await seed(client, tenants)
    assert db.SessionLocal is not None
    async with db.SessionLocal() as session:
        acme = await session.scalar(select(Tenant).where(Tenant.slug == "acme"))
        assert acme is not None
        ctx = TenantContext(tenant_id=acme.id, role=Role.MEMBER, api_key_id=uuid4())
        q = "What time is the on-call handover on Monday?"
        res = await search(session, ctx, q, embedder=get_embedding_provider(), reranker=get_reranker(), top_k=10)
        handbook_only = [h for h in res.hits if h.document_title == "oncall-handbook.md"]
        corr = await corroborate(
            session,
            ctx,
            q,
            handbook_only,  # as if the first pass had only surfaced the handbook
            embedder=get_embedding_provider(),
            reranker=get_reranker(),
            first_pass_top=len(handbook_only),
        )
    assert corr.anchor == "The on-call handover takes place every Monday at 10:00 IST."
    assert [c.document_title for c in corr.added] == ["fleet-charter.md"]  # the other source; not the cafeteria


async def test_ask_returns_validated_conflicts_and_logs_them(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    await seed(client, tenants)
    llm = get_llm_provider()
    assert isinstance(llm, FakeLLMProvider)
    seen: dict[str, str] = {}
    llm.on_call = lambda system, user: seen.update(user=user)
    llm.queue.append(
        json.dumps(
            {
                "answer": "The sources disagree: 10:00 IST [1] vs 09:30 IST [2]; neither replaces the other.",
                "citations": [],
                "abstain": False,
                "confidence": "medium",
                "conflicts": [
                    {
                        "topic": "handover time",
                        "claims": [{"value": "10:00 IST", "cite": 1}, {"value": "09:30 IST", "cite": 2}],
                        "resolved_by": None,
                    },
                    {
                        "topic": "invented",
                        "claims": [{"value": "Monday", "cite": 1}, {"value": "Monday", "cite": 2}],
                        "resolved_by": None,
                    },
                ],
            }
        )
    )
    try:
        r = await client.post(
            "/ask", headers=tenants["acme"].member, json={"question": "When is the on-call handover?"}
        )
    finally:
        llm.on_call = None
    assert r.status_code == 200, r.text
    body = r.json()
    assert "Today: " in seen["user"] and "· effective 2026-03-01" in seen["user"]  # dates reach the model
    assert len(body["conflicts"]) == 1  # the same-value "conflict" was dropped by the server
    k = body["conflicts"][0]
    assert {c["document_title"] for c in k["claims"]} == {"oncall-handbook.md", "fleet-charter.md"}
    assert k["resolved_by"] is None
    assert {c["n"] for c in body["citations"]} == {1, 2}  # both sources are citations, even with "citations": []
    assert db.SessionLocal is not None
    async with db.SessionLocal() as session:
        log = await session.scalar(select(QueryLog))
    assert log is not None and log.conflict_count == 1
