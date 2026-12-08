"""OpenTelemetry tracing (Milestone 7, note 12).

A *trace* is the tree of timed steps (spans) of one request: HTTP → retrieve (embed, dense, keyword, exact, fuse) →
corroborate → assemble → LLM → validate, plus every SQL query underneath. Logs say *what* happened; a trace shows
*where the time went* and in which order, per request.

    TRACING=off       (default) no SDK, no export: the OpenTelemetry API is a no-op, spans cost ~nothing
    TRACING=console   print finished spans to stdout (debugging)
    TRACING=otlp      batch-export to OTEL_EXPORTER_OTLP_ENDPOINT (Jaeger in docker-compose, :16686 UI)

What we instrument ourselves, instead of installing auto-instrumentation packages:
- the HTTP server span, in observability.RequestContextMiddleware (W3C `traceparent` in, `X-Trace-ID` out);
- one span per SQL statement, from two SQLAlchemy engine events (`instrument_engine`);
- the pipeline stages (`span()` below), with attributes that explain the result: counts, scores, token usage
  (OpenTelemetry GenAI conventions for the LLM span).
Privacy rule: no question text, document text or answer text in spans. Traces are often kept longer and seen by more
people than the data itself. Lengths and counts only.
"""

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.propagate import extract, inject
from opentelemetry.trace import Link, Span, SpanKind, Status, StatusCode

log = logging.getLogger(__name__)
tracer = trace.get_tracer("contextiq")
_configured = False


def configure(mode: str, *, service_name: str, endpoint: str | None = None, exporter: Any = None) -> None:
    """Install the SDK once per process. `exporter` lets tests pass an in-memory exporter."""
    global _configured
    if _configured or (mode == "off" and exporter is None):
        return
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter, SimpleSpanProcessor

    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    if exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(exporter))
    elif mode == "console":
        provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
    elif mode == "otlp":
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        # Batching: spans are queued and sent in the background every few seconds, never on the request path.
        url = endpoint.rstrip("/") + "/v1/traces" if endpoint else None
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=url)))
    else:
        raise ValueError(f"TRACING must be off, console or otlp, not {mode!r}")
    trace.set_tracer_provider(provider)
    _configured = True
    log.info("tracing on", extra={"tracing": mode, "service": service_name})


def shutdown() -> None:
    """Flush queued spans (worker exit, tests)."""
    provider = trace.get_tracer_provider()
    if hasattr(provider, "force_flush"):
        provider.force_flush()


_KINDS = {"internal": SpanKind.INTERNAL, "client": SpanKind.CLIENT, "consumer": SpanKind.CONSUMER}


@contextmanager
def span(
    name: str, timings: dict[str, float] | None = None, key: str | None = None, kind: str = "internal", **attrs: Any
) -> Iterator[Span]:
    """A child span of whatever is current. With `timings`, also records the duration in ms under `key` (or the
    name's last part), so the API's `timings_ms` and the trace always agree. Exceptions are recorded on the span
    and re-raised."""
    t = time.perf_counter()
    with tracer.start_as_current_span(name, kind=_KINDS[kind], attributes=_clean(attrs)) as s:
        try:
            yield s
        finally:
            if timings is not None:
                timings[key or name.rsplit(".", 1)[-1]] = (time.perf_counter() - t) * 1000


def set_attrs(**attrs: Any) -> None:
    """Add attributes to the current span (no-op when tracing is off)."""
    s = trace.get_current_span()
    if s.is_recording():
        s.set_attributes(_clean(attrs))


def event(name: str, **attrs: Any) -> None:
    trace.get_current_span().add_event(name, _clean(attrs))


def record_error(exc: BaseException) -> None:
    s = trace.get_current_span()
    s.record_exception(exc)
    s.set_status(Status(StatusCode.ERROR, type(exc).__name__))


def current_ids() -> tuple[str, str] | None:
    """(trace_id, span_id) of the current span as hex, for log lines; None outside any trace."""
    return current_ids_of(trace.get_current_span())


def current_ids_of(s: Span) -> tuple[str, str] | None:
    ctx = s.get_span_context()
    if not ctx.is_valid:
        return None
    return format(ctx.trace_id, "032x"), format(ctx.span_id, "016x")


def traceparent() -> str | None:
    """The current context as a W3C `traceparent` header value ("00-<trace>-<span>-01"), to store with queued work;
    None when nothing is being traced (tracing off)."""
    if not trace.get_current_span().get_span_context().is_valid:
        return None
    carrier: dict[str, str] = {}
    inject(carrier)
    return carrier.get("traceparent")


def link_to(value: str | None) -> list[Link]:
    """A span link to the context stored by `traceparent()`. A link, not a parent: the job runs later, maybe more
    than once (retries), in another process; it belongs to its own trace but should point at what caused it."""
    if not value:
        return []
    ctx = trace.get_current_span(extract({"traceparent": value})).get_span_context()
    return [Link(ctx)] if ctx.is_valid else []


def _clean(attrs: dict[str, Any]) -> dict[str, Any]:
    """OpenTelemetry attributes must be str/bool/int/float or lists of them; drop None."""
    out: dict[str, Any] = {}
    for k, v in attrs.items():
        if v is None:
            continue
        if isinstance(v, (str, bool, int, float)):
            out[k] = v
        elif isinstance(v, (list, tuple)):
            out[k] = [x if isinstance(x, (str, bool, int, float)) else str(x) for x in v]
        else:
            out[k] = str(v)
    return out


# --- SQL spans ------------------------------------------------------------------------------------------------------

_MAX_SQL = 400


def instrument_engine(engine: Any) -> None:
    """One span per SQL statement (child of the current stage span). Statement text only, never parameter values:
    parameters hold tenant ids, query vectors and user text."""
    from sqlalchemy import event as sa_event

    sync_engine = getattr(engine, "sync_engine", engine)
    if getattr(sync_engine, "_ciq_traced", False):
        return
    sync_engine._ciq_traced = True

    @sa_event.listens_for(sync_engine, "before_cursor_execute")
    def _start(conn, cursor, statement, parameters, context, executemany):  # noqa: ARG001
        if not trace.get_current_span().is_recording():
            return  # no parent → don't start orphan traces for pool pings, startup queries, the worker loop
        op = statement.lstrip().split(None, 1)[0].upper() if statement.strip() else "SQL"
        s = tracer.start_span(
            f"db {op}",
            kind=SpanKind.CLIENT,
            attributes={"db.system": "postgresql", "db.operation": op, "db.statement": statement[:_MAX_SQL]},
        )
        conn.info.setdefault("_ciq_spans", []).append(s)

    @sa_event.listens_for(sync_engine, "after_cursor_execute")
    def _end(conn, cursor, statement, parameters, context, executemany):  # noqa: ARG001
        spans = conn.info.get("_ciq_spans")
        if spans:
            s = spans.pop()
            if getattr(cursor, "rowcount", -1) is not None and cursor.rowcount >= 0:
                s.set_attribute("db.rows", cursor.rowcount)
            s.end()

    @sa_event.listens_for(sync_engine, "handle_error")
    def _error(ctx):
        spans = ctx.connection.info.get("_ciq_spans") if ctx.connection is not None else None
        if spans:
            s = spans.pop()
            s.record_exception(ctx.original_exception)
            s.set_status(Status(StatusCode.ERROR, type(ctx.original_exception).__name__))
            s.end()
