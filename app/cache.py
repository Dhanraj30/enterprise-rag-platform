"""Redis: shared state across API replicas and the worker.

What lives here, and why Redis rather than Postgres:
- corpus versions   `cv:{tenant}` → integer, bumped whenever a tenant's searchable content changes (a version finishes
                    indexing, a document is deleted). It is part of every answer-cache key, so a content change
                    makes every older cached answer for that tenant unreachable instantly — no scan, no delete.
- answer cache      `ans:{tenant}:{scope}:{cv}:{hash}` → JSON of a finished /ask response, TTL bounded.
- LLM token budget  `budget:{tenant}:{YYYYMMDD}` → tokens spent today (INCRBY), expires after 2 days.
- rate limits       `rl:{bucket}:{api_key}` → token bucket state, updated atomically by a Lua script (app/ratelimit.py).

Failure policy: **fail open, loudly**. Redis is an accelerator here, not a source of truth. If it is unreachable the
API keeps answering (no cache, in-process rate limits, no budget enforcement), logs a warning, and /ready reports
`redis: degraded`. The one risk of fail-open — a corpus-version bump lost while Redis is down — is bounded by the
cache TTL (default 1 h).

Tenant safety (spec 6.6 "avoid cross-tenant cache keys"): every key starts with the tenant id taken from the verified
API key, and answer keys also carry the ACL scope (restricted readers vs everyone else), because the same question
legitimately has different answers for a member and an HR admin.
"""

import hashlib
import json
import logging
import re
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.auth import TenantContext

log = logging.getLogger(__name__)

_client: Any = None  # redis.asyncio.Redis | fakeredis.FakeAsyncRedis | None
_WS = re.compile(r"\s+")


# --- lifecycle --------------------------------------------------------------------------------------


async def init_redis(url: str | None) -> None:
    """`redis://…` → real Redis; `fake://` → in-memory fakeredis (tests); empty → disabled."""
    global _client
    if not url:
        _client = None
        return
    if url.startswith("fake://"):
        from fakeredis import FakeAsyncRedis

        _client = FakeAsyncRedis(decode_responses=True)
        return
    from redis.asyncio import Redis

    _client = Redis.from_url(url, decode_responses=True, socket_timeout=0.5, socket_connect_timeout=0.5)
    try:
        await _client.ping()
    except Exception as e:  # fail open: keep the client, calls will retry and degrade individually
        log.warning("redis unreachable at startup (%s); continuing without cache/shared limits", type(e).__name__)


async def close_redis() -> None:
    global _client
    if _client is not None:
        try:
            await _client.aclose()
        except Exception:
            pass
    _client = None


def client() -> Any:
    return _client


async def ping() -> tuple[bool, str | None]:
    if _client is None:
        return False, "disabled (REDIS_URL empty)"
    try:
        await _client.ping()
        return True, None
    except Exception as e:
        return False, type(e).__name__


async def _safe(op: str, coro, default=None):
    try:
        return await coro
    except Exception as e:
        log.warning("redis %s failed: %s", op, type(e).__name__)
        return default


# --- corpus versions ----------------------------------------------------------------------------------


async def corpus_version(tenant_id: UUID) -> int:
    if _client is None:
        return 0
    v = await _safe("get cv", _client.get(f"cv:{tenant_id}"))
    return int(v) if v else 0


async def bump_corpus_version(tenant_id: UUID) -> None:
    """Call after any commit that changes what a tenant can retrieve. Cheap: one INCR."""
    if _client is not None:
        await _safe("incr cv", _client.incr(f"cv:{tenant_id}"))


# --- answer cache -------------------------------------------------------------------------------------


def normalize_question(q: str) -> str:
    """Case, whitespace and trailing punctuation do not change the meaning; anything else does (exact cache)."""
    return _WS.sub(" ", q.strip().lower()).rstrip(" ?!.")


def answer_key(tenant: TenantContext, cv: int, *, question: str, mode: str, top_k: int, model: str) -> str:
    scope = "restricted" if tenant.can_read_restricted() else "standard"
    material = json.dumps([normalize_question(question), mode, top_k, model], separators=(",", ":"))
    digest = hashlib.sha256(material.encode()).hexdigest()[:32]
    return f"ans:{tenant.tenant_id}:{scope}:{cv}:{digest}"


async def get_answer(key: str) -> dict | None:
    if _client is None:
        return None
    raw = await _safe("get answer", _client.get(key))
    return json.loads(raw) if raw else None


async def set_answer(key: str, payload: dict, ttl_seconds: int) -> None:
    if _client is not None and ttl_seconds > 0:
        await _safe("set answer", _client.set(key, json.dumps(payload, default=str), ex=ttl_seconds))


# --- per-tenant daily LLM token budget ------------------------------------------------------------------


def _budget_key(tenant_id: UUID) -> str:
    return f"budget:{tenant_id}:{datetime.now(UTC).strftime('%Y%m%d')}"


async def tokens_used_today(tenant_id: UUID) -> int:
    if _client is None:
        return 0
    v = await _safe("get budget", _client.get(_budget_key(tenant_id)))
    return int(v) if v else 0


async def add_tokens(tenant_id: UUID, n: int) -> None:
    if _client is None or n <= 0:
        return
    key = _budget_key(tenant_id)
    pipe = _client.pipeline()
    pipe.incrby(key, n)
    pipe.expire(key, 2 * 24 * 3600)
    await _safe("incr budget", pipe.execute())


def seconds_until_utc_midnight() -> int:
    now = datetime.now(UTC)
    return 24 * 3600 - (now.hour * 3600 + now.minute * 60 + now.second)
