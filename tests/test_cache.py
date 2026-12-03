"""Redis features: answer cache (and its safety), corpus-version invalidation, token budget, shared rate limits,
fail-open. Uses fakeredis (real Redis command + Lua semantics, in memory)."""

from uuid import uuid4

import pytest
from httpx import AsyncClient

from app import cache, worker
from app.config import get_settings
from app.llm import FakeLLMProvider, get_llm_provider
from app.ratelimit import TokenBucketLimiter
from tests.conftest import TenantFixture

LEAVE = (
    b"Classification: Internal\n\n# Leave policy\n\nEmployees receive 24 days of annual leave each financial year.\n"
)
LEAVE_V2 = (
    b"Classification: Internal\n\n# Leave policy\n\nEmployees receive 26 days of annual leave each financial year.\n"
)
SALARY = b"Classification: Restricted\n\n# Salary bands\n\nEngineering L5 salary band is 34 to 48 LPA.\n"
Q = "How many days of annual leave do employees receive?"


@pytest.fixture
def fake_llm() -> FakeLLMProvider:
    llm = get_llm_provider()
    assert isinstance(llm, FakeLLMProvider)
    llm.queue.clear()
    llm.calls = 0
    return llm


async def upload(client: AsyncClient, headers: dict, name: str, data: bytes) -> str:
    r = await client.post("/documents", headers=headers, files={"file": (name, data, "text/markdown")})
    return r.json()["document"]["id"]


async def ask(client: AsyncClient, headers: dict, q: str = Q) -> dict:
    r = await client.post("/ask", headers=headers, json={"question": q})
    assert r.status_code == 200, r.text
    return r.json()


# --- answer cache ---------------------------------------------------------------------------------------


async def test_repeat_question_is_served_from_cache_with_zero_tokens(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await upload(client, tenants["acme"].member, "leave.md", LEAVE)
    await worker.run_once()
    first = await ask(client, tenants["acme"].member)
    assert first["cached"] is False and first["usage"]["input_tokens"] > 0
    # case, whitespace and trailing punctuation are normalised away
    second = await ask(client, tenants["acme"].member, "  how many DAYS of annual leave do employees receive ")
    assert second["cached"] is True
    assert second["usage"] == {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
    assert second["answer"] == first["answer"] and second["citations"] == first["citations"]
    assert fake_llm.calls == 1


async def test_cache_never_crosses_tenants(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await upload(client, tenants["acme"].member, "leave.md", LEAVE)
    await worker.run_once()
    acme = await ask(client, tenants["acme"].member)
    assert acme["abstained"] is False
    orbit = await ask(client, tenants["orbit"].member)  # same question, other tenant, no documents
    assert orbit["cached"] is False
    assert orbit["citations"] == [] and "24 days" not in orbit["answer"]


async def test_cache_separates_acl_scopes(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await upload(client, tenants["acme"].member, "salary.md", SALARY)
    await worker.run_once()
    q = "What is the engineering L5 salary band?"
    hr = await ask(client, tenants["acme"].hr_admin, q)
    assert hr["abstained"] is False and hr["citations"]
    member = await ask(client, tenants["acme"].member, q)  # must NOT receive the HR admin's cached answer
    assert member["cached"] is False
    assert all(c["document_title"] != "salary.md" for c in member["citations"])
    assert "34 to 48" not in member["answer"]


async def test_new_document_version_invalidates_cached_answers(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    h = tenants["acme"].member
    doc_id = await upload(client, h, "leave.md", LEAVE)
    await worker.run_once()
    assert "24" in (await ask(client, h))["answer"]
    assert (await ask(client, h))["cached"] is True

    await client.put(f"/documents/{doc_id}", headers=h, files={"file": ("leave.md", LEAVE_V2, "text/markdown")})
    # before the new version is indexed nothing changed for readers: the cached answer is still valid
    assert (await ask(client, h))["cached"] is True
    await worker.run_once()  # indexing commits → corpus version bump
    fresh = await ask(client, h)
    assert fresh["cached"] is False and "26" in fresh["answer"]


async def test_deleting_a_document_invalidates_cached_answers(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    h = tenants["acme"].member
    doc_id = await upload(client, h, "leave.md", LEAVE)
    await worker.run_once()
    assert (await ask(client, h))["abstained"] is False
    assert (await client.delete(f"/documents/{doc_id}", headers=h)).status_code == 204
    after = await ask(client, h)
    assert after["cached"] is False and after["abstained"] is True and after["citations"] == []


async def test_failed_parses_are_not_cached(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await upload(client, tenants["acme"].member, "leave.md", LEAVE)
    await worker.run_once()
    fake_llm.queue.append("not json, sorry")
    bad = await ask(client, tenants["acme"].member)
    assert bad["abstain_reason"] == "unparseable_model_output"
    good = await ask(client, tenants["acme"].member)  # retried for real, not served the failure from cache
    assert good["cached"] is False and good["abstained"] is False


# --- token budget -------------------------------------------------------------------------------------------


async def test_daily_token_budget_blocks_new_llm_calls_but_not_cache_hits(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    h = tenants["acme"].member
    await upload(client, h, "leave.md", LEAVE)
    await worker.run_once()
    s = get_settings()
    old = s.tenant_daily_token_budget
    s.tenant_daily_token_budget = 1  # any one LLM call exhausts it
    try:
        assert (await ask(client, h))["cached"] is False  # spends tokens
        r = await client.post("/ask", headers=h, json={"question": "How long do employees get for annual leave?"})
        assert r.status_code == 429 and "budget" in r.json()["detail"]
        assert int(r.headers["retry-after"]) > 0
        assert (await ask(client, h))["cached"] is True  # the cached answer is still served
        # other tenants have their own budget
        assert (await client.post("/ask", headers=tenants["orbit"].member, json={"question": "hi"})).status_code == 200
    finally:
        s.tenant_daily_token_budget = old
    assert await cache.tokens_used_today(uuid4()) == 0


# --- shared rate limits ---------------------------------------------------------------------------------------


async def test_rate_limit_state_is_shared_across_replicas(client: AsyncClient) -> None:
    """Two limiter objects with the same name = two API replicas. They must share one bucket in Redis.
    (`client` starts the app lifespan, which connects Redis; without it both would fall back to local buckets.)"""
    assert cache.client() is not None
    key = uuid4()
    replica_a = TokenBucketLimiter("shared-test", rate_per_minute=60, burst=3)
    replica_b = TokenBucketLimiter("shared-test", rate_per_minute=60, burst=3)
    results = [await replica_a.check(key), await replica_b.check(key), await replica_a.check(key)]
    assert all(ok for ok, _ in results)
    ok, retry_after = await replica_b.check(key)
    assert ok is False and 0 < retry_after <= 1.0  # 60/min → one token per second


# --- fail open --------------------------------------------------------------------------------------------------


async def test_without_redis_everything_still_works(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    saved = cache._client
    cache._client = None
    try:
        await upload(client, tenants["acme"].member, "leave.md", LEAVE)
        await worker.run_once()
        a = await ask(client, tenants["acme"].member)
        b = await ask(client, tenants["acme"].member)
        assert a["abstained"] is False and b["cached"] is False  # no cache, but answers
        ready = (await client.get("/ready")).json()
        assert ready["status"] == "ready" and ready["checks"]["redis"]["status"] == "degraded"
        limiter = TokenBucketLimiter("local-fallback", rate_per_minute=60, burst=1)
        assert (await limiter.check(uuid4()))[0] is True  # in-process bucket takes over
    finally:
        cache._client = saved
