"""OpenTelemetry tracing (note 12): the span tree of /ask, /ask/stream and an ingestion job, trace propagation in
(traceparent) and out (X-Trace-ID, log lines), across the job queue (span link), and the privacy rule.

Spans go to an in-memory exporter. The SDK is installed once per process (OpenTelemetry allows one global tracer
provider), so it stays installed for the rest of the test session; that is harmless, the exporter is cleared per test.
"""

import json
import logging
import time

import pytest
from httpx import AsyncClient
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind, StatusCode
from sqlalchemy import select, text

from app import db, tracing, worker
from app.llm import FakeLLMProvider, LLMDelta, LLMResult
from app.models import IngestionJob
from app.observability import JsonFormatter
from tests.conftest import TenantFixture
from tests.test_streaming import LEAVE, Q, parse_sse
from tests.test_streaming import fake_llm as fake_llm  # noqa: F401  (a fixture)

EXPORTER = InMemorySpanExporter()


@pytest.fixture(autouse=True)
def spans() -> InMemorySpanExporter:
    tracing.configure("off", service_name="contextiq-test", exporter=EXPORTER)
    EXPORTER.clear()
    return EXPORTER


def finished() -> list[ReadableSpan]:
    return list(EXPORTER.get_finished_spans())


def one(spans: list[ReadableSpan], name: str) -> ReadableSpan:
    found = [s for s in spans if s.name == name]
    assert len(found) == 1, f"{name}: {len(found)} spans among {sorted({s.name for s in spans})}"
    return found[0]


def hexid(trace_id: int) -> str:
    return format(trace_id, "032x")


async def upload_and_index(client: AsyncClient, t: dict[str, TenantFixture]) -> str:
    r = await client.post("/documents", headers=t["acme"].member, files={"file": ("leave.md", LEAVE, "text/markdown")})
    assert r.status_code == 201
    assert await worker.run_once() == 1
    return r.headers["X-Trace-ID"]


# --- /ask: one trace, every stage under the server span -------------------------------------------------------


async def test_ask_is_one_trace_with_every_stage_under_the_server_span(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await upload_and_index(client, tenants)
    EXPORTER.clear()
    r = await client.post("/ask", headers=tenants["acme"].member, json={"question": Q})
    assert r.status_code == 200 and r.json()["abstained"] is False
    spans = finished()

    server = one(spans, "POST /ask")
    assert server.kind == SpanKind.SERVER and server.parent is None
    assert server.attributes["http.route"] == "/ask" and server.attributes["http.response.status_code"] == 200
    assert r.headers["X-Trace-ID"] == hexid(server.context.trace_id)
    assert {s.context.trace_id for s in spans} == {server.context.trace_id}  # one request = one trace

    by_id = {s.context.span_id: s for s in spans}

    def parent(s: ReadableSpan) -> str:
        return by_id[s.parent.span_id].name

    # FastAPI's own spans: auth + rate limit run as `fastapi.dependencies`, the route as `fastapi.endpoint`
    endpoint = one(spans, "fastapi.endpoint")
    assert parent(endpoint) == "POST /ask" and parent(one(spans, "fastapi.dependencies")) == "POST /ask"
    auth_sql = [s for s in spans if s.parent and s.parent.span_id == one(spans, "fastapi.dependencies").context.span_id]
    assert auth_sql and "api_keys" in auth_sql[0].attributes["db.statement"]

    first = one(spans, "retrieve")
    assert parent(first) == "fastapi.endpoint"
    for stage in ("retrieve.embed_query", "retrieve.dense", "retrieve.keyword"):
        assert any(s.name == stage and s.parent.span_id == first.context.span_id for s in spans), stage
    for stage in ("cache.lookup", "rag.corroborate", "rag.assemble", "rag.guard_scan", "rag.validate"):
        assert parent(one(spans, stage)) == "fastapi.endpoint", stage
    assert first.attributes["mode"] == "hybrid" and first.attributes["hits"] > 0

    llm = one(spans, "chat fake-1")
    assert llm.kind == SpanKind.CLIENT and parent(llm) == "fastapi.endpoint"
    assert llm.attributes["gen_ai.provider.name"] == "fake"
    assert llm.attributes["gen_ai.usage.input_tokens"] > 0
    assert llm.attributes["gen_ai.response.finish_reasons"] == ("stop",)

    # SQL: one span per statement, under the stage that ran it; the statement text but no parameter values
    dense = one([s for s in spans if s.parent and s.parent.span_id == first.context.span_id], "retrieve.dense")
    sql = [s for s in spans if s.parent and s.parent.span_id == dense.context.span_id]
    assert sql and all(s.name == "db SELECT" and s.kind == SpanKind.CLIENT for s in sql)
    assert "embedding" in sql[0].attributes["db.statement"]
    assert any(s.name == "db INSERT" and "query_logs" in s.attributes["db.statement"] for s in spans)

    # the pipeline order is visible in the timeline
    order = [one(spans, n).start_time for n in ("rag.assemble", "rag.guard_scan", "chat fake-1", "rag.validate")]
    assert order == sorted(order)
    assert first.end_time <= one(spans, "rag.assemble").start_time


async def test_spans_never_carry_question_document_or_key_text(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await upload_and_index(client, tenants)
    r = await client.post("/ask", headers=tenants["acme"].member, json={"question": Q})
    assert r.status_code == 200
    forbidden = ["annual leave", "24 days", "carried over", tenants["acme"].member["X-API-Key"], r.json()["answer"]]
    values: list[str] = []
    for s in finished():
        values += [str(v) for v in s.attributes.values()]
        values += [str(v) for e in s.events for v in e.attributes.values()]
    blob = "\n".join(values).lower()
    for text_ in forbidden:
        assert text_.lower() not in blob, f"{text_!r} leaked into a span"


async def test_gate_abstention_is_an_event_and_no_llm_span(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    r = await client.post("/ask", headers=tenants["acme"].member, json={"question": "anything at all?"})
    assert r.json()["abstain_reason"] == "no_evidence"
    spans = finished()
    endpoint = one(spans, "fastapi.endpoint")
    assert [e.name for e in endpoint.events] == ["rag.gate_abstained"]
    assert endpoint.events[0].attributes["reason"] == "no_evidence"
    assert not [s for s in spans if s.name.startswith("chat ")]


# --- propagation in and out -----------------------------------------------------------------------------------


async def test_incoming_traceparent_is_continued_and_route_template_names_the_span(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    caller_trace, caller_span = "4bf92f3577b34da6a3ce929d0e0e4736", "00f067aa0ba902b7"
    r = await client.get(
        "/documents/00000000-0000-0000-0000-000000000000",
        headers=tenants["acme"].member | {"traceparent": f"00-{caller_trace}-{caller_span}-01"},
    )
    assert r.status_code == 404
    server = one(finished(), "GET /documents/{document_id}")  # the template, not the id: bounded span names
    assert hexid(server.context.trace_id) == caller_trace
    assert format(server.parent.span_id, "016x") == caller_span and server.parent.is_remote
    assert r.headers["X-Trace-ID"] == caller_trace


async def test_log_lines_carry_the_trace_and_span_id() -> None:
    fmt = JsonFormatter()
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "hello", (), None)
    assert "trace_id" not in json.loads(fmt.format(record))  # outside any trace
    with tracing.span("work") as s:
        out = json.loads(fmt.format(record))
    ctx = s.get_span_context()
    assert out["trace_id"] == hexid(ctx.trace_id) and out["span_id"] == format(ctx.span_id, "016x")


async def test_5xx_marks_the_server_span_as_error(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.routers import health

    monkeypatch.setattr(health, "_expected_migration_head", lambda: "not-the-current-head")
    r = await client.get("/ready")
    assert r.status_code == 503
    server = one(finished(), "GET /ready")
    assert server.status.status_code == StatusCode.ERROR and server.attributes["http.response.status_code"] == 503


# --- streaming --------------------------------------------------------------------------------------------------


async def test_stream_llm_span_has_time_to_first_token_and_server_span_covers_the_body(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider
) -> None:
    await upload_and_index(client, tenants)
    EXPORTER.clear()
    r = await client.post("/ask/stream", headers=tenants["acme"].member, json={"question": Q})
    assert parse_sse(r.text)[-1][0] == "final"
    spans = finished()
    server, llm = one(spans, "POST /ask/stream"), one(spans, "chat fake-1")
    endpoint = one(spans, "fastapi.endpoint")
    assert llm.parent.span_id == endpoint.context.span_id  # opened (and peeked) inside the endpoint…
    assert endpoint.end_time < llm.end_time  # …but it outlives it: the answer streams after the endpoint returned
    assert [e.name for e in llm.events][:2] == ["accepted", "first_token"]
    assert 0 <= llm.attributes["llm.time_to_first_token_ms"] <= (llm.end_time - llm.start_time) / 1e6
    assert "llm.cancelled" not in llm.attributes and llm.attributes["gen_ai.usage.output_tokens"] > 0
    # the body (the whole answer) is sent after the endpoint returns: the server span must still include it
    validate = one(spans, "rag.validate")
    assert validate.parent.span_id == server.context.span_id
    assert server.end_time >= validate.end_time >= llm.end_time
    assert server.attributes["tenant"] != "-" and server.attributes["request.id"]


async def test_disconnected_stream_marks_the_llm_span_cancelled(
    client: AsyncClient, tenants: dict[str, TenantFixture], fake_llm: FakeLLMProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.llm import traced_stream

    async def slow(system: str, user: str, *, max_tokens: int):
        yield LLMDelta("")
        yield LLMDelta('{"answer": "Leave')
        yield LLMResult(text="", model="fake-1", provider="fake", input_tokens=1, output_tokens=1, latency_ms=1)

    monkeypatch.setattr(fake_llm, "stream", slow)
    gen = traced_stream(fake_llm, "s", "u", max_tokens=10)
    assert (await anext(gen)).text == "" and (await anext(gen)).text  # the user saw the first piece…
    await gen.aclose()  # …and left
    llm = one(finished(), "chat fake-1")
    assert llm.attributes["llm.cancelled"] is True and "gen_ai.usage.input_tokens" not in llm.attributes


# --- ingestion: a job is its own trace, linked to the upload ------------------------------------------------------


async def test_worker_job_is_its_own_trace_linked_to_the_upload_request(
    client: AsyncClient, tenants: dict[str, TenantFixture]
) -> None:
    upload_trace = await upload_and_index(client, tenants)
    spans = finished()
    job = one(spans, "ingest.job")
    assert job.kind == SpanKind.CONSUMER and job.parent is None
    assert hexid(job.context.trace_id) != upload_trace  # the job runs later, in another process: its own trace…
    assert [hexid(link.context.trace_id) for link in job.links] == [upload_trace]  # …that points at its cause
    assert job.attributes["job.outcome"] == "succeeded" and job.attributes["chunks"] > 0
    for stage in ("ingest.load", "ingest.parse", "ingest.chunk", "ingest.embed", "ingest.store"):
        assert one(spans, stage).parent.span_id == job.context.span_id, stage
    store = one(spans, "ingest.store")
    assert any(s.name == "db INSERT" and s.parent.span_id == store.context.span_id for s in spans)

    async with db.SessionLocal() as s:  # type: ignore[misc]
        stored = await s.scalar(select(IngestionJob.traceparent))
    assert stored is not None and stored.startswith(f"00-{upload_trace}-")


async def test_failed_job_span_records_the_error(
    client: AsyncClient, tenants: dict[str, TenantFixture], monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.ingestion import pipeline

    def broken_parse(data: bytes, mime: str):
        raise RuntimeError("parser exploded")

    monkeypatch.setattr(pipeline, "parse", broken_parse)
    await client.post("/documents", headers=tenants["acme"].member, files={"file": ("x.md", LEAVE, "text/markdown")})
    await worker.run_once()
    spans = finished()
    job = one(spans, "ingest.job")
    assert job.attributes["job.outcome"] == "failed" and job.status.status_code == StatusCode.ERROR
    assert any(e.name == "exception" for e in job.events)
    assert one(spans, "ingest.parse").status.status_code == StatusCode.ERROR


# --- helpers ----------------------------------------------------------------------------------------------------


async def test_sql_outside_a_trace_creates_no_orphan_spans(client: AsyncClient) -> None:
    assert db.engine is not None
    async with db.engine.connect() as conn:
        await conn.execute(text("SELECT 1"))  # pool pings, the worker's poll loop: not worth a trace each
    assert finished() == []


def test_span_timings_and_trace_are_the_same_measurement() -> None:
    timings: dict[str, float] = {}
    with tracing.span("retrieve.dense", timings):
        time.sleep(0.01)
    s = one(finished(), "retrieve.dense")
    assert abs(timings["dense"] - (s.end_time - s.start_time) / 1e6) < 1.0


def test_traceparent_round_trip_and_attribute_cleaning() -> None:
    assert tracing.traceparent() is None  # nothing current → nothing to store
    with tracing.span("upload") as s:
        tp = tracing.traceparent()
    (link,) = tracing.link_to(tp)
    assert link.context.trace_id == s.get_span_context().trace_id
    assert tracing.link_to(None) == [] and tracing.link_to("garbage") == []
    assert tracing._clean({"a": None, "b": 1, "c": ["x", 2], "d": object.__name__}) == {
        "b": 1,
        "c": ["x", 2],
        "d": "object",
    }
