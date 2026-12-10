"""Multi-part questions (M6, note 14): the gate, the planner's output parsing and failure modes, the reserved-slot
merge, and the wiring into /ask (rerank after the gate, sub-queries under the same ACL, planner tokens counted)."""

from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app import cache, db
from app.config import get_settings
from app.generation.planner import merge_interleaved, multi_part_signals, parse_plan, plan_queries
from app.llm import FakeLLMProvider, LLMError, LLMResult
from app.models import Tenant
from app.rerank import get_reranker
from app.retrieval.base import Candidate
from tests.conftest import TenantFixture
from tests.test_generation import ask, fake_llm, seed  # noqa: F401  (fixture re-export)
from tests.test_streaming import stream

TWO_PART = "How many days of annual leave do employees get, and how often do robots publish telemetry?"
PLAN = '{"queries": ["annual leave days per year", "robot telemetry publish interval"]}'


# --- unit: the gate ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "signals"),
    [
        ("Which topic does the consumer read, and what incident hit it in April?", ["and_question"]),
        ("What is the payload limit and at what speed can it move?", ["and_question"]),
        ("The Feb outage was a Sev1 - how soon must the postmortem be published?", ["dash_question"]),
        ("Compare the battery life of Pick-1 and Pick-2.", ["compare"]),
        ("How much longer does the Pick-2 battery last than the Pick-1 battery?", ["comparative_than"]),
        ("Who approves a waiver? Which form is used?", ["two_questions"]),
        # one question each: a comma, a noun list, a money threshold after "more than"
        ("Per the employee handbook, what is the probation period?", []),
        ("What are the leave and travel policies?", []),
        ("Do purchases of more than ₹50,000 need CFO approval?", []),
    ],
)
def test_gate_flags_questions_that_ask_several_things(question: str, signals: list[str]) -> None:
    assert multi_part_signals(question) == signals


# --- unit: parsing the planner's output -------------------------------------------------------------------


def test_parse_plan_keeps_distinct_sub_queries_only() -> None:
    q = "What is A, and what is B?"
    text = '```json\n{"queries": ["What is A, and what is B?", " A  definition ", "a definition", "", 7, "B"]}\n```'
    assert parse_plan(text, q, max_queries=3) == ["A definition", "B"]  # question itself, dupes, junk dropped
    assert parse_plan('{"queries": ["a", "b", "c", "d"]}', q, max_queries=3) == ["a", "b", "c"]


def test_a_single_rewritten_query_is_not_a_split() -> None:
    assert parse_plan('{"queries": ["only one rewrite"]}', "What is A?", max_queries=3) == []


@pytest.mark.parametrize("text", ["no json here", '{"query": "a"}', '{"queries": "a, b"}'])
def test_parse_plan_rejects_anything_but_the_expected_json(text: str) -> None:
    with pytest.raises(ValueError):
        parse_plan(text, "What is A?", max_queries=3)


async def test_planner_runs_only_when_the_mode_and_the_gate_allow_it() -> None:
    llm = FakeLLMProvider()
    one_part = "What is the probation period?"
    assert (await plan_queries(llm, TWO_PART, mode="off")).queries == []
    assert (await plan_queries(llm, one_part, mode="auto")).queries == []
    assert llm.calls == 0  # neither called the LLM

    llm.queue.append(PLAN)
    p = await plan_queries(llm, TWO_PART, mode="auto")
    assert p.signals == ["and_question"] and len(p.queries) == 2 and p.input_tokens > 0 and p.error is None

    llm.queue.append('{"queries": ["probation length", "probation rules"]}')
    assert len((await plan_queries(llm, one_part, mode="always")).queries) == 2
    assert llm.calls == 2


async def test_planner_failures_fall_back_to_the_question_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    llm = FakeLLMProvider(queue=["Sure! Here are some queries: leave, telemetry"])
    p = await plan_queries(llm, TWO_PART, mode="auto")
    assert p.queries == [] and p.error == "ValueError"

    async def down(system: str, user: str, *, max_tokens: int) -> LLMResult:
        raise LLMError("provider unavailable")

    monkeypatch.setattr(llm, "complete", down)
    p = await plan_queries(llm, TWO_PART, mode="auto")
    assert p.queries == [] and p.error == "LLMError"


async def test_the_planner_never_sees_document_text() -> None:
    seen: list[str] = []
    llm = FakeLLMProvider(queue=[PLAN], on_call=lambda system, user: seen.append(system + user))
    await plan_queries(llm, TWO_PART, mode="auto")
    assert seen and "evidence" not in seen[0].lower() and TWO_PART in seen[0]


# --- unit: merging sub-query results ----------------------------------------------------------------------


def c(i: int) -> Candidate:
    return Candidate(
        chunk_id=UUID(int=i),
        document_id=UUID(int=100 + i),
        document_title=f"d{i}.md",
        section_path=None,
        page_number=None,
        text=f"t{i}",
        score=0.0,
    )


def test_merge_interleaves_by_rank_and_skips_chunks_already_taken() -> None:
    original = [c(1), c(2), c(3), c(4)]
    sub_a = [c(1), c(5), c(6)]  # its best chunk is also the original's best
    sub_b = [c(7), c(8)]
    merged = [x.chunk_id.int for x in merge_interleaved(original, [sub_a, sub_b])]
    # rank 1: 1, (1 taken), 7 · rank 2: 2, 5, 8 · rank 3: 3, 6 · rank 4: 4
    assert merged == [1, 7, 2, 5, 8, 3, 6, 4]


def test_merge_without_sub_queries_is_the_original_ranking() -> None:
    assert [x.chunk_id.int for x in merge_interleaved([c(2), c(1)], [])] == [2, 1]


# --- integration: /ask -------------------------------------------------------------------------------------


@pytest.fixture
def planner_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "query_planner", "auto")


async def test_planned_question_searches_each_part_and_counts_the_planner_tokens(
    client: AsyncClient,
    tenants: dict[str, TenantFixture],
    fake_llm: FakeLLMProvider,  # noqa: F811
    planner_on: None,
) -> None:
    await seed(client, tenants)
    fake_llm.queue.append(PLAN)  # first call = planner; the answer call uses the fake's default behaviour
    body = await ask(client, tenants["acme"].member, TWO_PART, top_k=3)
    assert fake_llm.calls == 2
    mp = body["context"]["multi_part"]
    assert mp["signals"] == ["and_question"] and mp["reranked"] is True
    assert mp["search_queries"] == ["annual leave days per year", "robot telemetry publish interval"]
    assert mp["planner_tokens"] > 0 and mp["planner_error"] is None
    # top_k=3 = rank 1 of the original and of each sub-query: every part of the question has a passage
    titles = " ".join(body["context"]["included_titles"])
    assert "leave-policy.md" in titles and "telemetry.md" in titles

    async with db.SessionLocal() as session:  # type: ignore[misc]
        acme = await session.scalar(select(Tenant).where(Tenant.slug == "acme"))
    usage = body["usage"]
    assert usage["input_tokens"] + usage["output_tokens"] == await cache.tokens_used_today(acme.id)


async def test_sub_queries_cannot_reach_documents_the_caller_may_not_read(
    client: AsyncClient,
    tenants: dict[str, TenantFixture],
    fake_llm: FakeLLMProvider,  # noqa: F811
    planner_on: None,
) -> None:
    await seed(client, tenants)
    q = "What is the L5 salary band, and how many days of annual leave do employees get?"
    fake_llm.queue.append('{"queries": ["Engineering L5 salary band", "annual leave days"]}')
    body = await ask(client, tenants["acme"].member, q)
    assert body["context"]["multi_part"]["search_queries"] == ["Engineering L5 salary band", "annual leave days"]
    assert "salary-bands.md" not in " ".join(body["context"]["included_titles"])  # Restricted: hr_admin only


async def test_a_failed_plan_still_answers_from_the_question_alone(
    client: AsyncClient,
    tenants: dict[str, TenantFixture],
    fake_llm: FakeLLMProvider,  # noqa: F811
    planner_on: None,
) -> None:
    await seed(client, tenants)
    fake_llm.queue.append("I cannot help with planning.")
    body = await ask(client, tenants["acme"].member, TWO_PART)
    mp = body["context"]["multi_part"]
    assert mp["search_queries"] == [] and mp["planner_error"] == "ValueError"
    assert body["context"]["included_titles"] and fake_llm.calls == 2  # answered from the original search


async def test_one_part_questions_are_untouched(
    client: AsyncClient,
    tenants: dict[str, TenantFixture],
    fake_llm: FakeLLMProvider,  # noqa: F811
    planner_on: None,
) -> None:
    await seed(client, tenants)
    body = await ask(client, tenants["acme"].member, "How many days of annual leave do employees get?")
    assert body["context"]["multi_part"] is None and fake_llm.calls == 1  # no planner call, no rerank


async def test_multi_part_rerank_happens_after_the_weak_evidence_gate(
    client: AsyncClient,
    tenants: dict[str, TenantFixture],
    fake_llm: FakeLLMProvider,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cross-encoder logits are often negative; the gate's threshold (0.0) is for fused RRF scores. Gating on the
    reranked score would abstain on every multi-part question whose best logit is below zero."""
    await seed(client, tenants)
    monkeypatch.setattr(get_reranker(), "score", lambda q, texts: [-3.0 - i for i in range(len(texts))])
    body = await ask(client, tenants["acme"].member, TWO_PART)
    assert body["context"]["multi_part"]["reranked"] is True
    assert body["abstain_reason"] != "weak_evidence" and fake_llm.calls == 1


async def test_stream_reports_the_plan_in_the_final_event(
    client: AsyncClient,
    tenants: dict[str, TenantFixture],
    fake_llm: FakeLLMProvider,  # noqa: F811
    planner_on: None,
) -> None:
    await seed(client, tenants)
    fake_llm.queue.append(PLAN)
    events = await stream(client, tenants["acme"].member, TWO_PART)
    final = dict(events)["final"]
    assert final["context"]["multi_part"]["search_queries"] == [
        "annual leave days per year",
        "robot telemetry publish interval",
    ]


async def test_planner_respects_the_daily_token_budget(
    client: AsyncClient,
    tenants: dict[str, TenantFixture],
    fake_llm: FakeLLMProvider,  # noqa: F811
    planner_on: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await seed(client, tenants)
    monkeypatch.setattr(get_settings(), "tenant_daily_token_budget", 1)
    await ask(client, tenants["acme"].member, "How many days of annual leave do employees get?")  # spends > 1
    for path in ("/ask", "/ask/stream"):
        fake_llm.calls = 0
        resp = await client.post(path, headers=tenants["acme"].member, json={"question": TWO_PART})
        assert resp.status_code == 429 and fake_llm.calls == 0  # refused before the planner's call
