"""Request IDs, structured (JSON) logging, access logs, and a safe error envelope.

Production rules this enforces:
- Every request gets an id (`X-Request-ID` from the client if present, else a UUID), echoed in the response and
  attached to every log line emitted while handling it (via a contextvar). Support tickets quote the id; you grep it.
- Logs are one JSON object per line → ingestible by CloudWatch / Loki / Datadog without parsing regexes.
- Unhandled exceptions never leak stack traces to clients: a JSON `{"error": ..., "request_id": ...}` with 500,
  while the full traceback goes to the log with the same request id.
- Basic security headers on every response.
- Tracing (app/tracing.py, note 12): FastAPI ≥ 0.165 creates the OpenTelemetry server span itself, outside every
  middleware, as soon as a tracer provider is installed (W3C `traceparent` continued, route-template names, ends
  after the last body byte). This middleware only enriches it (request id, tenant) and returns its trace id as
  `X-Trace-ID`; every log line carries the same trace id, so a log line leads to its trace and back.
"""

import contextvars
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from opentelemetry import trace
from starlette.middleware.base import BaseHTTPMiddleware

from app import tracing

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
tenant_var: contextvars.ContextVar[str] = contextvars.ContextVar("tenant", default="-")

access_log = logging.getLogger("access")


class JsonFormatter(logging.Formatter):
    """One JSON object per line. Extra fields passed via `extra={...}` are merged in."""

    _skip = set(vars(logging.LogRecord("", 0, "", 0, "", (), None)).keys()) | {"message", "asctime"}

    def format(self, record: logging.LogRecord) -> str:
        out = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + f".{int(record.msecs):03d}Z",
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": request_id_var.get(),
            "tenant": tenant_var.get(),
        }
        ids = tracing.current_ids()
        if ids:
            out["trace_id"], out["span_id"] = ids
        for k, v in record.__dict__.items():
            if k not in self._skip and not k.startswith("_"):
                out[k] = v
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, default=str)


def configure_logging(level: str = "INFO", json_logs: bool = True) -> None:
    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler()
    handler.setFormatter(
        JsonFormatter() if json_logs else logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    root.addHandler(handler)
    root.setLevel(level)
    # uvicorn's own access log duplicates ours; keep its error log
    logging.getLogger("uvicorn.access").disabled = True
    for noisy in ("httpx", "httpcore", "huggingface_hub", "fastembed"):
        logging.getLogger(noisy).setLevel("WARNING")


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        token = request_id_var.set(rid)
        tenant_var.set("-")
        start = time.perf_counter()
        span = trace.get_current_span()  # FastAPI's server span (non-recording when tracing is off)
        span.set_attribute("request.id", rid)
        try:
            response = await call_next(request)
        except Exception:
            # BaseHTTPMiddleware re-raises; the exception handler below produces the response. Log here with the id.
            access_log.exception("unhandled error", extra={"method": request.method, "path": request.url.path})
            raise
        finally:
            request_id_var.reset(token)
        elapsed_ms = (time.perf_counter() - start) * 1000
        # The endpoint runs in a child task (BaseHTTPMiddleware), so a contextvar it sets is invisible here;
        # request.state is the scope's shared dict, so auth leaves the tenant there for us (app/auth.py).
        tenant = getattr(request.state, "tenant_id", "-")
        span.set_attribute("tenant", tenant)
        response.headers["X-Request-ID"] = rid
        if ids := tracing.current_ids_of(span):
            response.headers["X-Trace-ID"] = ids[0]
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        request_id_var.set(rid)  # for the access log line below
        access_log.info(
            "request",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "ms": round(elapsed_ms, 1),  # until the headers; a streamed body continues (the span covers it)
                "tenant": tenant,
            },
        )
        return response


def install(app: FastAPI) -> None:
    app.add_middleware(RequestContextMiddleware)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:  # noqa: ARG001
        rid = request.headers.get("x-request-id") or request_id_var.get()
        return JSONResponse(
            status_code=500,
            content={"error": "internal server error", "request_id": rid},
            headers={"X-Request-ID": rid},
        )
