from httpx import AsyncClient


async def test_health_reports_db_and_pgvector(client: AsyncClient) -> None:
    resp = await client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["db"] == "ok"
    # pgvector extension is installed and reports a version like "0.8.0"
    assert body["pgvector"] and body["pgvector"][0].isdigit()
