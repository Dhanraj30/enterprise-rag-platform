"""Retrieval tests with the fake providers (hashed bag-of-words embeddings, Jaccard reranker):
word overlap drives similarity, which is enough to test ranking plumbing, isolation and ACL filtering."""

from httpx import AsyncClient

from app import worker
from app.retrieval.base import Candidate
from app.retrieval.fusion import rrf_fuse
from tests.conftest import TenantFixture

LEAVE = b"Classification: Internal\n\n# Leave policy\n\nEmployees receive 24 days of annual leave each year.\n"
TELEMETRY = b"Classification: Internal\n\n# Telemetry\n\nRobots publish telemetry every 5 seconds to Kafka.\n"
SALARY = b"Classification: Restricted\n\n# Salary bands\n\nEngineering L5 salary band is 34 to 48 LPA.\n"
ORBIT_LEAVE = b"Classification: Internal\n\n# Leave policy\n\nStaff receive 15 days of annual leave each year.\n"


async def seed_docs(client: AsyncClient, t: dict[str, TenantFixture]) -> None:
    for name, data in [("leave-policy.md", LEAVE), ("telemetry.md", TELEMETRY), ("salary-bands.md", SALARY)]:
        await client.post("/documents", headers=t["acme"].member, files={"file": (name, data, "text/markdown")})
    await client.post(
        "/documents", headers=t["orbit"].member, files={"file": ("leave-policy.md", ORBIT_LEAVE, "text/markdown")}
    )
    assert await worker.run_once() == 4


async def search(client: AsyncClient, headers: dict[str, str], query: str, **kw) -> dict:
    resp = await client.post("/search", headers=headers, json={"query": query, **kw})
    assert resp.status_code == 200, resp.text
    return resp.json()


# --- ranking ------------------------------------------------------------------------------------


async def test_each_mode_finds_the_relevant_document(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    await seed_docs(client, tenants)
    for mode in ("dense", "keyword", "hybrid"):
        body = await search(client, tenants["acme"].member, "how many days of annual leave", mode=mode, rerank=False)
        assert body["mode"] == mode
        assert body["hits"], mode
        assert body["hits"][0]["document_title"] == "leave-policy.md", mode
        assert body["hits"][0]["section_path"] == "Leave policy"
        assert body["latency_ms"] >= 0


async def test_hybrid_hit_records_ranks_from_both_retrievers(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    await seed_docs(client, tenants)
    body = await search(client, tenants["acme"].member, "robots telemetry kafka", mode="hybrid", rerank=False)
    top = body["hits"][0]
    assert top["document_title"] == "telemetry.md"
    assert set(top["retriever_ranks"]) == {"dense", "keyword"}


async def test_rerank_flag_is_reported(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    await seed_docs(client, tenants)
    assert (await search(client, tenants["acme"].member, "annual leave", rerank=True))["reranked"] is True
    assert (await search(client, tenants["acme"].member, "annual leave", rerank=False))["reranked"] is False


async def test_keyword_search_with_unknown_terms_returns_nothing(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    await seed_docs(client, tenants)
    body = await search(client, tenants["acme"].member, "zebra quantum lasagne", mode="keyword")
    assert body["hits"] == []
    assert body["reranked"] is False


async def test_top_k_is_respected(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    await seed_docs(client, tenants)
    body = await search(client, tenants["acme"].member, "leave telemetry salary", top_k=1, mode="dense")
    assert len(body["hits"]) == 1


# --- isolation and ACL ----------------------------------------------------------------------------


async def test_tenants_never_see_each_others_chunks(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    await seed_docs(client, tenants)
    acme = await search(client, tenants["acme"].member, "annual leave days", top_k=50, mode="hybrid")
    orbit = await search(client, tenants["orbit"].member, "annual leave days", top_k=50, mode="hybrid")
    assert all("24 days" in h["text"] or "15 days" not in h["text"] for h in acme["hits"])
    assert all("15 days" not in h["text"] for h in acme["hits"])
    assert all("24 days" not in h["text"] for h in orbit["hits"])
    assert orbit["hits"] and orbit["hits"][0]["document_title"] == "leave-policy.md"


async def test_restricted_documents_are_hidden_from_members(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    await seed_docs(client, tenants)
    member = await search(client, tenants["acme"].member, "engineering L5 salary band", top_k=50, mode="hybrid")
    assert all(h["document_title"] != "salary-bands.md" for h in member["hits"])

    hr = await search(client, tenants["acme"].hr_admin, "engineering L5 salary band", top_k=5, mode="hybrid")
    assert hr["hits"][0]["document_title"] == "salary-bands.md"


# --- validation -----------------------------------------------------------------------------------


async def test_search_requires_auth_and_valid_body(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    assert (await client.post("/search", json={"query": "x"})).status_code == 401
    assert (await client.post("/search", headers=tenants["acme"].member, json={"query": ""})).status_code == 422
    assert (
        await client.post("/search", headers=tenants["acme"].member, json={"query": "x", "mode": "magic"})
    ).status_code == 422


# --- fusion unit test -----------------------------------------------------------------------------


def _cand(cid: int, retriever: str, rank: int) -> Candidate:
    from uuid import UUID

    return Candidate(
        chunk_id=UUID(int=cid),
        document_id=UUID(int=100 + cid),
        document_title=f"doc{cid}",
        section_path=None,
        page_number=None,
        text="",
        score=0.0,
        retriever_ranks={retriever: rank},
    )


def test_rrf_prefers_chunks_found_by_both_retrievers() -> None:
    dense = [_cand(1, "dense", 1), _cand(2, "dense", 2), _cand(3, "dense", 3)]
    keyword = [_cand(3, "keyword", 1), _cand(4, "keyword", 2)]
    fused = rrf_fuse(dense, keyword)
    assert [c.chunk_id.int for c in fused][:2] == [3, 1]  # 3 appears in both lists → wins despite rank 3 in dense
    assert fused[0].retriever_ranks == {"dense": 3, "keyword": 1}
    assert abs(fused[0].score - (1 / 63 + 1 / 61)) < 1e-9
    assert dense[2].retriever_ranks == {"dense": 3}  # inputs are not mutated
