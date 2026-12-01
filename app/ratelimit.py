"""Per-API-key rate limiting (token bucket).

Why: one tenant's script must not starve the others, and LLM calls cost money/quota. Limits are per *API key*
(not per IP): keys are the unit of identity here, and several users may share a NAT.

Scope of this implementation: in-process. Correct for a single API replica; with N replicas each one allows
N× the limit. The Redis-backed version (atomic INCR/EXPIRE or a Lua token bucket) is Milestone 7 — the interface
(`RateLimiter.check(key, cost)`) stays the same.

Two buckets per key: general requests (e.g. 120/min) and expensive `/ask` calls (e.g. 20/min), configurable.
"""

import time
from dataclasses import dataclass, field
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status

from app.auth import CurrentTenant, TenantContext
from app.config import get_settings


@dataclass
class _Bucket:
    tokens: float
    updated: float


@dataclass
class TokenBucketLimiter:
    rate_per_minute: float
    burst: float | None = None
    _buckets: dict[UUID, _Bucket] = field(default_factory=dict)

    def check(self, key: UUID, cost: float = 1.0, now: float | None = None) -> tuple[bool, float]:
        """Returns (allowed, retry_after_seconds)."""
        now = time.monotonic() if now is None else now
        cap = self.burst if self.burst is not None else self.rate_per_minute
        b = self._buckets.get(key)
        if b is None:
            b = self._buckets[key] = _Bucket(tokens=cap, updated=now)
        refill = (now - b.updated) * (self.rate_per_minute / 60.0)
        b.tokens = min(cap, b.tokens + refill)
        b.updated = now
        if b.tokens >= cost:
            b.tokens -= cost
            return True, 0.0
        need = cost - b.tokens
        return False, need / (self.rate_per_minute / 60.0)

    def reset(self) -> None:
        self._buckets.clear()


_general: TokenBucketLimiter | None = None
_ask: TokenBucketLimiter | None = None


def limiters() -> tuple[TokenBucketLimiter, TokenBucketLimiter]:
    global _general, _ask
    if _general is None or _ask is None:
        s = get_settings()
        _general = TokenBucketLimiter(rate_per_minute=s.rate_limit_per_minute)
        _ask = TokenBucketLimiter(rate_per_minute=s.ask_rate_limit_per_minute)
    return _general, _ask


def _enforce(limiter: TokenBucketLimiter, tenant: TenantContext, request: Request) -> None:
    allowed, retry_after = limiter.check(tenant.api_key_id)
    if not allowed:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "rate limit exceeded for this API key",
            headers={"Retry-After": str(max(1, int(retry_after + 0.999)))},
        )


async def rate_limited(tenant: CurrentTenant, request: Request) -> TenantContext:
    general, _ = limiters()
    _enforce(general, tenant, request)
    return tenant


async def ask_rate_limited(tenant: CurrentTenant, request: Request) -> TenantContext:
    general, ask = limiters()
    _enforce(general, tenant, request)
    _enforce(ask, tenant, request)
    return tenant


# Drop-in replacements for CurrentTenant on routes that should be limited.
LimitedTenant = Annotated[TenantContext, Depends(rate_limited)]
AskLimitedTenant = Annotated[TenantContext, Depends(ask_rate_limited)]
