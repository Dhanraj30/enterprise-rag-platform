"""Fixes driven by the 130-doc eval: identifier matching, per-document caps, rerank default."""

from uuid import UUID

from httpx import AsyncClient

from app import worker
from app.config import get_settings
from app.generation.context import assemble
from app.retrieval.base import Candidate
from app.retrieval.exact import extract_identifiers
from tests.conftest import TenantFixture

INC3 = b"Classification: Internal\n\n# INC-2026-003\n\nSev1, 42 minutes. Root cause: expired TLS certificate.\n"
INC8 = b"Classification: Internal\n\n# INC-2026-008\n\nSev2, 2 hours. Root cause: expired TLS certificate on staging.\n"
INC12 = b"Classification: Internal\n\n# INC-2026-012\n\nSev3. Root cause: expired certificate alert misrouted.\n"


def test_extract_identifiers_finds_codes_and_ignores_plain_words() -> None:
    assert extract_identifiers("What caused INC-2026-003 and how long did it last?") == ["INC-2026-003"]
    assert extract_identifiers("status of ticket FLEET-4821 please") == ["FLEET-4821"]
    assert extract_identifiers("consumers of fleet.telemetry.v2") == ["fleet.telemetry.v2"]
    assert extract_identifiers("L5 salary band") == ["L5"]
    assert extract_identifiers("deployed to ap-south-1 region") == ["ap-south-1"]
    assert extract_identifiers("how many days of annual leave") == []
    assert extract_identifiers("is v2 newer than v1") == []  # bare version words are too common


async def test_identifier_question_ranks_the_right_incident_first(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    h = tenants["acme"].member
    for name, data in [("INC-2026-003.md", INC3), ("INC-2026-008.md", INC8), ("INC-2026-012.md", INC12)]:
        await client.post("/documents", headers=h, files={"file": (name, data, "text/markdown")})
    assert await worker.run_once() == 3
    r = await client.post(
        "/search",
        headers=h,
        json={"query": "what caused INC-2026-003 and how long did it last", "mode": "hybrid", "top_k": 3},
    )
    hits = r.json()["hits"]
    assert hits[0]["document_title"] == "INC-2026-003.md", [x["document_title"] for x in hits]
    assert hits[0]["retriever_ranks"].get("exact") == 1


async def test_search_rerank_defaults_to_server_setting(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    h = tenants["acme"].member
    await client.post("/documents", headers=h, files={"file": ("a.md", INC3, "text/markdown")})
    await worker.run_once()
    body = (await client.post("/search", headers=h, json={"query": "expired TLS certificate"})).json()
    assert body["reranked"] is get_settings().rerank_enabled
    body = (await client.post("/search", headers=h, json={"query": "expired TLS certificate", "rerank": True})).json()
    assert body["reranked"] is True


def _cand(i: int, doc: int, section: str) -> Candidate:
    return Candidate(
        chunk_id=UUID(int=i),
        document_id=UUID(int=500 + doc),
        document_title=f"doc{doc}",
        section_path=section,
        page_number=None,
        text=f"unique words for chunk {i} " + " ".join(f"w{i}{j}" for j in range(20)),
        score=1.0,
    )


def test_assemble_caps_chunks_per_document() -> None:
    hits = [_cand(i, doc=1, section=f"S{i}") for i in range(1, 7)] + [_cand(7, doc=2, section="T")]
    trace = assemble(hits, max_tokens=100_000, max_items=8, max_per_document=3)
    assert [e.chunk_id.int for e in trace.included] == [1, 2, 3, 7]
    assert sum(1 for x in trace.excluded if x.reason == "max 3 per document") == 3
