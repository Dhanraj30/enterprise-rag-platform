"""API-key authentication → tenant context.

Security rule (spec 6.6): the tenant is derived from the *verified credential*, never from a request body or
query parameter. A client cannot say "I am tenant X"; it can only present a key, and the key *is* a tenant.

Flow per request:
    X-API-Key header → sha256 → look up api_keys.key_hash → TenantContext(tenant_id, role)
"""

import hashlib
import secrets
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import bind_tenant, get_session
from app.models import ApiKey, Role
from app.observability import tenant_var

KEY_PREFIX = "ciq_"  # makes keys recognisable in logs/secret scanners


@dataclass(frozen=True)
class TenantContext:
    tenant_id: UUID
    role: Role
    api_key_id: UUID

    def can_read_restricted(self) -> bool:
        return self.role in (Role.HR_ADMIN, Role.EXEC)


def generate_api_key() -> str:
    """A new random key. 32 bytes → 43 url-safe chars. Shown to the user once; we store only its hash."""
    return KEY_PREFIX + secrets.token_urlsafe(32)


def hash_api_key(key: str) -> str:
    # Plain SHA-256 is fine here (not bcrypt): the input is 256 bits of randomness, so brute force is
    # infeasible. Slow hashes exist to protect *low-entropy* passwords.
    return hashlib.sha256(key.encode()).hexdigest()


async def get_current_tenant(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    x_api_key: Annotated[str | None, Header()] = None,
) -> TenantContext:
    if not x_api_key:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing X-API-Key header")

    result = await session.execute(
        select(ApiKey).where(ApiKey.key_hash == hash_api_key(x_api_key), ApiKey.revoked_at.is_(None))
    )
    api_key = result.scalar_one_or_none()
    if api_key is None:
        # Same message for "unknown" and "revoked": don't leak which it was.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid API key")

    # Everything after authentication runs inside the tenant: Postgres row-level security (note 11).
    await bind_tenant(session, api_key.tenant_id)
    # For log lines: the contextvar covers this request's task, request.state the middleware's access log line.
    tenant_var.set(str(api_key.tenant_id))
    request.state.tenant_id = str(api_key.tenant_id)
    return TenantContext(tenant_id=api_key.tenant_id, role=api_key.role, api_key_id=api_key.id)


# Routes declare `tenant: CurrentTenant` and get a verified TenantContext, or the request ends with 401.
CurrentTenant = Annotated[TenantContext, Depends(get_current_tenant)]
