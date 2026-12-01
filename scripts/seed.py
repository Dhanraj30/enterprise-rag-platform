"""Create the demo tenants and API keys.

    uv run python -m scripts.seed

Idempotent: tenants are created if missing; a key is created only if no key with that label exists for the
tenant (we cannot recover a plaintext key, so existing ones are left alone). New plaintext keys are printed
once and appended to data/seed-keys.json (git-ignored).
"""

import asyncio
import json

from sqlalchemy import select

from app import db
from app.auth import generate_api_key, hash_api_key
from app.config import get_settings
from app.models import ApiKey, Role, Tenant

TENANTS = [
    ("acme", "Acme Robotics Pvt. Ltd."),
    ("orbit", "Orbit Learning Inc."),
    ("nimbus", "Nimbus Vision Pvt. Ltd."),
]
KEYS = [  # (tenant slug, label, role)
    ("acme", "acme-member", Role.MEMBER),
    ("acme", "acme-hr-admin", Role.HR_ADMIN),
    ("acme", "acme-admin", Role.ADMIN),
    ("orbit", "orbit-member", Role.MEMBER),
    ("orbit", "orbit-admin", Role.ADMIN),
    ("nimbus", "nimbus-member", Role.MEMBER),
    ("nimbus", "nimbus-admin", Role.ADMIN),
]


async def main() -> None:
    settings = get_settings()
    await db.init_engine(settings.database_url)
    assert db.SessionLocal is not None
    out_path = settings.data_dir / "seed-keys.json"
    created: dict[str, str] = {}

    async with db.SessionLocal() as session:
        tenants: dict[str, Tenant] = {}
        for slug, name in TENANTS:
            tenant = await session.scalar(select(Tenant).where(Tenant.slug == slug))
            if tenant is None:
                tenant = Tenant(slug=slug, name=name)
                session.add(tenant)
                await session.flush()
                print(f"created tenant {slug}")
            tenants[slug] = tenant

        for slug, label, role in KEYS:
            tenant = tenants[slug]
            exists = await session.scalar(
                select(ApiKey).where(ApiKey.tenant_id == tenant.id, ApiKey.label == label, ApiKey.revoked_at.is_(None))
            )
            if exists:
                print(f"key {label!r} already exists (not shown again)")
                continue
            plaintext = generate_api_key()
            session.add(ApiKey(tenant_id=tenant.id, key_hash=hash_api_key(plaintext), role=role, label=label))
            created[label] = plaintext
            print(f"created key {label!r} ({role}): {plaintext}")

        await session.commit()

    if created:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        existing = json.loads(out_path.read_text()) if out_path.exists() else {}
        existing.update(created)
        out_path.write_text(json.dumps(existing, indent=2) + "\n")
        print(f"\nkeys saved to {out_path}")

    await db.dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
