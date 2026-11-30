from httpx import AsyncClient

from tests.conftest import TenantFixture

LEAVE_MD = b"Classification: Internal\n\n# Leave policy\n\nEmployees get 24 days of annual leave.\n"
SALARY_MD = b"Classification: Restricted\n\n# Salary bands\n\nL3: 18-24 LPA.\n"


def upload(name: str, data: bytes) -> dict:
    return {"file": (name, data, "application/octet-stream")}


# --- auth -------------------------------------------------------------------------------------


async def test_missing_api_key_is_401(client: AsyncClient) -> None:
    resp = await client.get("/documents")
    assert resp.status_code == 401


async def test_unknown_api_key_is_401(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    resp = await client.get("/documents", headers={"X-API-Key": "ciq_not-a-real-key"})
    assert resp.status_code == 401


# --- upload -----------------------------------------------------------------------------------


async def test_upload_creates_document_and_job(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    resp = await client.post("/documents", headers=tenants["acme"].member, files=upload("leave-policy.md", LEAVE_MD))
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["duplicate"] is False
    assert body["job_id"]
    doc = body["document"]
    assert doc["title"] == "leave-policy.md"
    assert doc["mime_type"] == "text/markdown"
    assert doc["status"] == "pending"
    assert doc["classification"] == "internal"
    assert len(doc["versions"]) == 1

    detail = await client.get(f"/documents/{doc['id']}", headers=tenants["acme"].member)
    assert detail.status_code == 200
    assert detail.json()["jobs"][0]["status"] == "queued"
    assert detail.json()["chunk_count"] == 0


async def test_classification_is_sniffed_from_first_line(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    resp = await client.post("/documents", headers=tenants["acme"].member, files=upload("salary-bands.md", SALARY_MD))
    assert resp.status_code == 201
    assert resp.json()["document"]["classification"] == "restricted"


async def test_explicit_classification_wins(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    resp = await client.post(
        "/documents",
        headers=tenants["acme"].member,
        files=upload("leave-policy.md", LEAVE_MD),
        data={"classification": "confidential"},
    )
    assert resp.status_code == 201
    assert resp.json()["document"]["classification"] == "confidential"


async def test_duplicate_upload_is_idempotent(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    first = await client.post("/documents", headers=tenants["acme"].member, files=upload("a.md", LEAVE_MD))
    second = await client.post("/documents", headers=tenants["acme"].member, files=upload("renamed.md", LEAVE_MD))
    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert second.json()["job_id"] is None
    assert second.json()["document"]["id"] == first.json()["document"]["id"]

    listing = await client.get("/documents", headers=tenants["acme"].member)
    assert listing.json()["total"] == 1


async def test_same_bytes_different_tenants_are_separate_documents(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    a = await client.post("/documents", headers=tenants["acme"].member, files=upload("a.md", LEAVE_MD))
    b = await client.post("/documents", headers=tenants["orbit"].member, files=upload("a.md", LEAVE_MD))
    assert a.status_code == 201 and b.status_code == 201
    assert a.json()["document"]["id"] != b.json()["document"]["id"]


async def test_unsupported_type_is_415(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    resp = await client.post("/documents", headers=tenants["acme"].member, files=upload("virus.exe", b"MZ..."))
    assert resp.status_code == 415


async def test_path_traversal_in_filename_is_neutralised(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    resp = await client.post("/documents", headers=tenants["acme"].member, files=upload("../../etc/passwd.txt", b"x"))
    assert resp.status_code == 201
    assert resp.json()["document"]["title"] == "passwd.txt"


# --- tenant isolation -------------------------------------------------------------------------


async def test_other_tenant_cannot_see_or_delete_document(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    created = await client.post("/documents", headers=tenants["acme"].member, files=upload("a.md", LEAVE_MD))
    doc_id = created.json()["document"]["id"]

    assert (await client.get(f"/documents/{doc_id}", headers=tenants["orbit"].member)).status_code == 404
    assert (await client.delete(f"/documents/{doc_id}", headers=tenants["orbit"].member)).status_code == 404
    assert (await client.get("/documents", headers=tenants["orbit"].member)).json()["total"] == 0
    # still there for the owner
    assert (await client.get(f"/documents/{doc_id}", headers=tenants["acme"].member)).status_code == 200


# --- delete -----------------------------------------------------------------------------------


async def test_delete_removes_document(client: AsyncClient, tenants: dict[str, TenantFixture]) -> None:
    created = await client.post("/documents", headers=tenants["acme"].member, files=upload("a.md", LEAVE_MD))
    doc_id = created.json()["document"]["id"]
    assert (await client.delete(f"/documents/{doc_id}", headers=tenants["acme"].member)).status_code == 204
    assert (await client.get(f"/documents/{doc_id}", headers=tenants["acme"].member)).status_code == 404
    # and the same bytes can be uploaded again (the hash is no longer taken)
    again = await client.post("/documents", headers=tenants["acme"].member, files=upload("a.md", LEAVE_MD))
    assert again.status_code == 201
