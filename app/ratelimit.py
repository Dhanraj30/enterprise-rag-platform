"""Per-API-key rate limiting (token bucket), shared across replicas via Redis.

Why per API key, not per IP: keys are the identity and billing unit; many users share a NAT; one tenant's script
must not starve the others. Two buckets: general requests (120/min) and the expensive /ask (20/min).

Why Redis: an in-process bucket is per replica — 3 API containers would allow 3× the limit. The bucket state lives in
one Redis hash per key and is updated by a **Lua script**, which Redis runs atomically: read tokens → refill by
elapsed time → take or refuse → write back, with no race between two replicas hitting the same key.

Fallback: if Redis is disabled or failing, the in-process bucket is used (fail open, logged). Same algorithm, so the
behaviour only loses cross-replica sharing.
"""

import time
from dataclasses import dataclass, field
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status

from app import cache
from app.auth import CurrentTenant, TenantContext
from app.config import get_settings

# KEYS[1] = bucket key; ARGV = capacity, refill_per_second, now_seconds, cost, ttl_seconds
# returns {allowed (0|1), retry_after_ms}
TOKEN_BUCKET_LUA = """
local cap = tonumber(ARGV[1])
local rate = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local cost = tonumber(ARGV[4])
local state = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local tokens = tonumber(state[1])
local ts = tonumber(state[2])
if tokens == nil then tokens = cap; ts = now end
tokens = math.min(cap, tokens + math.max(0, now - ts) * rate)
local allowed = 0
local retry_ms = 0
if tokens >= cost then
  tokens = tokens - cost
  allowed = 1
else
  retry_ms = math.ceil((cost - tokens) / rate * 1000)
end
redis.call('HSET', KEYS[1], 'tokens', tokens, 'ts', now)
redis.call('EXPIRE', KEYS[1], tonumber(ARGV[5]))
return {allowed, retry_ms}
"""


@dataclass
class _Bucket:
    tokens: float
    updated: float


@dataclass
class TokenBucketLimiter:
    """Redis-backed when Redis is available, in-process otherwise. `check()` is the only interface callers use."""

    name: str
    rate_per_minute: float
    burst: float | None = None
    _local: dict[UUID, _Bucket] = field(default_factory=dict)
    _script: object | None = None

    @property
    def capacity(self) -> float:
        return self.burst if self.burst is not None else self.rate_per_minute

    async def check(self, key: UUID, cost: float = 1.0) -> tuple[bool, float]:
        """Returns (allowed, retry_after_seconds)."""
        r = cache.client()
        if r is not None:
            try:
                if self._script is None:
                    self._script = r.register_script(TOKEN_BUCKET_LUA)
                allowed, retry_ms = await self._script(
                    keys=[f"rl:{self.name}:{key}"],
                    args=[self.capacity, self.rate_per_minute / 60.0, time.time(), cost, 120],
                )
                return bool(int(allowed)), int(retry_ms) / 1000.0
            except Exception:
                pass  # fail open to the local bucket below
        return self._check_local(key, cost, time.monotonic())

    def _check_local(self, key: UUID, cost: float, now: float) -> tuple[bool, float]:
        b = self._local.get(key)
        if b is None:
            b = self._local[key] = _Bucket(tokens=self.capacity, updated=now)
        b.tokens = min(self.capacity, b.tokens + (now - b.updated) * (self.rate_per_minute / 60.0))
        b.updated = now
        if b.tokens >= cost:
            b.tokens -= cost
            return True, 0.0
        return False, (cost - b.tokens) / (self.rate_per_minute / 60.0)

    async def reset(self) -> None:
        self._local.clear()
        r = cache.client()
        if r is not None:
            async for k in r.scan_iter(match=f"rl:{self.name}:*"):
                await r.delete(k)


_general: TokenBucketLimiter | None = None
_ask: TokenBucketLimiter | None = None


def limiters() -> tuple[TokenBucketLimiter, TokenBucketLimiter]:
    global _general, _ask
    if _general is None or _ask is None:
        s = get_settings()
        _general = TokenBucketLimiter("general", rate_per_minute=s.rate_limit_per_minute)
        _ask = TokenBucketLimiter("ask", rate_per_minute=s.ask_rate_limit_per_minute)
    return _general, _ask


async def _enforce(limiter: TokenBucketLimiter, tenant: TenantContext) -> None:
    allowed, retry_after = await limiter.check(tenant.api_key_id)
    if not allowed:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "rate limit exceeded for this API key",
            headers={"Retry-After": str(max(1, int(retry_after + 0.999)))},
        )


async def rate_limited(tenant: CurrentTenant) -> TenantContext:
    general, _ = limiters()
    await _enforce(general, tenant)
    return tenant


async def ask_rate_limited(tenant: CurrentTenant) -> TenantContext:
    general, ask = limiters()
    await _enforce(general, tenant)
    await _enforce(ask, tenant)
    return tenant


# Drop-in replacements for CurrentTenant on routes that should be limited.
LimitedTenant = Annotated[TenantContext, Depends(rate_limited)]
AskLimitedTenant = Annotated[TenantContext, Depends(ask_rate_limited)]
