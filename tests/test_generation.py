"""Generation tests with the fake LLM provider: context assembly, citation validation, abstention paths, /ask."""

from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app import db, worker
from app.config import get_settings
from app.generation.context import assemble, render_evidence
from app.generation.service import NO_EVIDENCE_ANSWER, RETRY_ANSWER, parse_model_json, validate_citations
from app.llm import FakeLLMProvider, get_llm_provider
from app.models import QueryLog
from app.retrieval.base import Candidate
from tests.conftest import TenantFixture

LEAVE = (
    b"Classification: Internal\n\n# Leave policy\n\n## Annual leave\n\nEmployees receive 24 days of annual leave "
    b"each financial year.\n\n## Carry-over\n\nUp to 8 days of annual leave may be carried over; "
    b"they expire on 30 June.\n"
)
TELEMETRY = b"Classification: Internal\n\n# Telemetry\n\nRobots publish telemetry every 5 seconds to Kafka.\n"
SALARY = b"Classification: Restricted\n\n# Salary bands\n\nEngineering L5 salary band is 34 to 48 LPA.\n"


@pytest.fixture
def fake_llm() -> FakeLLMProvider:
    llm = get_llm_provider()
    assert isinstance(llm, FakeLLMProvider)
    llm.queue.clear()
    llm.calls = 0
    return llm


async def seed(client: AsyncClient, t: dict[str, TenantFixture]) -> None:
    for name, data in [("leave-policy.md", LEAVE), ("telemetry.md", TELEMETRY), ("salary-bands.md", SALARY)]:
        await client.post("/documents", headers=t["acme"].member, files={"file": (name, data, "text/markdown")})
    assert await worker.run_once() == 3


async def ask(client: AsyncClient, headers: dict[str, str], q: str, **kw) -> dict:
    resp = await client.post("/ask", headers=headers, json={"question": q, **kw})
    assert resp.status_code == 200, resp.text
    return resp.json()


# --- unit: context assembly -------------------------------------------------------------------------


def cand(i: int, text: str, doc: int = 1, section: str | None = "S", score: float = 1.0) -> Candidate:
    return Candidate(
        chunk_id=UUID(int=i),
        document_id=UUID(int=100 + doc),
        document_title=f"doc{doc}.md",
        section_path=section,
        page_number=None,
        text=text,
        score=score,
    )


def test_assemble_numbers_evidence_and_dedupes() -> None:
    hits = [
        cand(1, "Employees receive 24 days of annual leave each year."),
        cand(2, "Employees receive 24 days of annual leave each year!", section="S2"),  # near-duplicate text
        cand(3, "Something else entirely about robots and kafka topics.", section="S"),  # duplicate section of #1
        cand(4, "Carry-over is capped at 8 days.", section="Carry"),
    ]
    trace = assemble(hits, max_tokens=1000, max_items=8)
    assert [e.n for e in trace.included] == [1, 2]
    assert [e.chunk_id.int for e in trace.included] == [1, 4]
    reasons = {x.chunk_id.int: x.reason for x in trace.excluded}
    assert reasons[2] == "near-duplicate text"
    assert reasons[3] == "duplicate section"
    rendered = render_evidence(trace)
    assert rendered.startswith("[1] doc1.md › S\n")
    assert "[2] doc1.md › Carry" in rendered


def test_assemble_respects_token_budget_and_max_items() -> None:
    # distinct vocabulary per hit so the near-duplicate filter does not fire; only the budget should cut
    hits = [cand(i, " ".join(f"term{i}x{j}" for j in range(80)), section=f"S{i}") for i in range(1, 10)]
    trace = assemble(hits, max_tokens=600, max_items=8)
    assert trace.used_tokens <= 600
    assert 1 <= len(trace.included) < len(hits)
    assert trace.excluded and all(x.reason == "token budget" for x in trace.excluded)
    assert sum(e.tokens for e in trace.included) == trace.used_tokens
    trace2 = assemble(hits, max_tokens=100_000, max_items=3)
    assert len(trace2.included) == 3 and trace2.excluded[0].reason == "max_items 3"


# --- unit: parsing + citation validation ---------------------------------------------------------------


def test_parse_model_json_tolerates_fences_and_prose() -> None:
    assert parse_model_json('{"answer": "x", "citations": [1]}') == {"answer": "x", "citations": [1]}
    assert parse_model_json('```json\n{"answer": "x", "citations": []}\n```')["answer"] == "x"
    assert parse_model_json('Sure! Here it is: {"answer": "y", "citations": [2]} hope that helps')["citations"] == [2]
    assert parse_model_json("not json at all") is None
    assert parse_model_json("[1, 2, 3]") is None


def test_validate_citations_drops_unknown_numbers_and_reads_inline_markers() -> None:
    trace = assemble([cand(1, "a b c d", section="A"), cand(2, "e f g h", section="B")], max_tokens=1000)
    kept, dropped = validate_citations([2, 7, "x", 2], "Answer [1] and [9].", trace)
    assert [c.n for c in kept] == [1, 2]
    assert dropped == [7, 9]
    assert kept[0].document_title == "doc1.md" and kept[0].excerpt == "a b c d"


# --- /ask end to end (fake LLM) ---------------------------------------------------------------------------


async def test_ask_returns_grounded_answer_with_validated_citations(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await seed(client, tenants)
    body = await ask(client, tenants["acme"].member, "How many days of annual leave do employees receive?")
    assert body["abstained"] is False
    assert "24 days" in body["answer"]
    assert body["citations"], body
    assert body["citations"][0]["document_title"] == "leave-policy.md"
    assert body["citations"][0]["section_path"] == "Leave policy > Annual leave"
    assert body["dropped_citations"] == []
    assert body["provider"] == "fake" and body["model"] == "fake-1"
    assert body["context"]["included"][0] == 1
    assert body["latency_ms"]["total"] >= body["latency_ms"]["retrieval"]
    assert fake_llm.calls == 1


async def test_ask_abstains_when_model_abstains(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await seed(client, tenants)
    body = await ask(client, tenants["acme"].member, "What is the parking policy for electric scooters?")
    assert body["abstained"] is True
    assert body["abstain_reason"] in ("model_abstained", "weak_evidence", "no_evidence")
    assert body["citations"] == []


async def test_an_abstention_is_never_a_blank_answer(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    # Gemini abstains with an empty "answer" string: the user saw nothing, and the eval judge read it as "did not
    # abstain" (15 correct abstentions graded 0, found 2026-12-09).
    await seed(client, tenants)
    fake_llm.queue.append('{"answer": "", "citations": [], "abstain": true, "confidence": "low"}')
    body = await ask(client, tenants["acme"].member, "How many days of annual leave do employees receive?")
    assert body["abstained"] is True and body["abstain_reason"] == "model_abstained"
    assert body["answer"] == NO_EVIDENCE_ANSWER
    fake_llm.queue.append('{"answer": "Leave is')  # cut off mid-JSON → unparseable: say "try again", not "no evidence"
    body = await ask(client, tenants["acme"].member, "How many days of annual leave do employees get each year?")
    assert body["abstain_reason"] == "unparseable_model_output" and body["answer"] == RETRY_ANSWER


async def test_invalid_citations_are_dropped_and_unsupported_answers_become_abstentions(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await seed(client, tenants)
    # model cites evidence numbers that were never in the context → must not leak as citations
    fake_llm.queue.append(
        '{"answer": "Leave is 24 days [7].", "citations": [7, 42], "abstain": false, "confidence": "high"}'
    )
    body = await ask(client, tenants["acme"].member, "How many days of annual leave do employees receive?")
    assert body["abstained"] is True
    assert body["abstain_reason"] == "unsupported_answer"
    assert body["citations"] == []
    assert sorted(body["dropped_citations"]) == [7, 42]


async def test_unparseable_model_output_is_an_abstention_not_a_500(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await seed(client, tenants)
    fake_llm.queue.append("I am a language model and I refuse to speak JSON today.")
    body = await ask(client, tenants["acme"].member, "How many days of annual leave do employees receive?")
    assert body["abstained"] is True and body["abstain_reason"] == "unparseable_model_output"


async def test_weak_evidence_gate_skips_the_llm(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await seed(client, tenants)
    settings = get_settings()
    old = settings.abstain_min_score
    settings.abstain_min_score = 0.99  # fake reranker (Jaccard) never reaches this
    try:
        body = await ask(client, tenants["acme"].member, "How many days of annual leave do employees receive?")
    finally:
        settings.abstain_min_score = old
    assert body["abstained"] is True and body["abstain_reason"] == "weak_evidence"
    assert body["usage"]["input_tokens"] == 0
    assert fake_llm.calls == 0


async def test_member_cannot_get_restricted_answer_but_hr_admin_can(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await seed(client, tenants)
    member = await ask(client, tenants["acme"].member, "What is the engineering L5 salary band?")
    assert all(c["document_title"] != "salary-bands.md" for c in member["citations"])
    assert "34 to 48" not in member["answer"]

    hr = await ask(client, tenants["acme"].hr_admin, "What is the engineering L5 salary band?")
    assert hr["abstained"] is False
    assert hr["citations"][0]["document_title"] == "salary-bands.md"


async def test_other_tenant_gets_no_acme_evidence(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await seed(client, tenants)
    body = await ask(client, tenants["orbit"].member, "How many days of annual leave do employees receive?")
    assert body["abstained"] is True and body["abstain_reason"] == "no_evidence"
    assert body["citations"] == []


async def test_every_ask_is_logged(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await seed(client, tenants)
    await ask(client, tenants["acme"].member, "How many days of annual leave do employees receive?")
    await ask(client, tenants["orbit"].member, "anything at all")
    assert db.SessionLocal is not None
    async with db.SessionLocal() as session:
        logs = (await session.scalars(select(QueryLog).order_by(QueryLog.created_at))).all()
    assert len(logs) == 2
    assert logs[0].abstained is False and logs[0].citation_count >= 1 and logs[0].llm_provider == "fake"
    assert logs[1].abstained is True and logs[1].abstain_reason == "no_evidence" and logs[1].input_tokens == 0


async def test_ask_validation(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    assert (await client.post("/ask", json={"question": "x"})).status_code == 401
    assert (await client.post("/ask", headers=tenants["acme"].member, json={"question": ""})).status_code == 422
