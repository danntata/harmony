"""Seed the demo tenant + admin user for local dev.

Run inside the api container:
    docker compose exec api python -m harmony_api.seed
Idempotent — safe to re-run.
"""

import asyncio
import os

from sqlalchemy import select

from harmony_core.db import make_engine, make_session_factory
from harmony_core.models import (
    DEFAULT_TENANT_ID,
    Membership,
    Tenant,
    TenantSettings,
    User,
)

from .auth import hash_password

ADMIN_EMAIL = os.environ.get("SEED_ADMIN_EMAIL", "admin@harmonycapital.dev")
ADMIN_PASSWORD = os.environ.get("SEED_ADMIN_PASSWORD", "harmony-admin-1")

# Only mode-agnostic brand accents: :root-injected tokens override BOTH light
# and dark palettes, so ground/ink stay with the prefers-color-scheme defaults
# until per-mode tenant tokens land (docs/04 §4.4 mode: {light, dark}).
DEFAULT_THEME = {
    "--steel": "#4a6b8a",
    "--gold": "#b08a3e",
}


async def seed() -> None:
    engine = make_engine()
    factory = make_session_factory(engine)
    async with factory() as session:
        async with session.begin():
            tenant = await session.get(Tenant, DEFAULT_TENANT_ID)
            if tenant is None:
                tenant = Tenant(
                    id=DEFAULT_TENANT_ID, slug="harmony", name="Harmony Capital"
                )
                session.add(tenant)
                print(f"created tenant {tenant.slug} ({tenant.id})")

            settings = await session.get(TenantSettings, DEFAULT_TENANT_ID)
            if settings is None:
                session.add(
                    TenantSettings(
                        tenant_id=DEFAULT_TENANT_ID,
                        brand_name="Harmony Capital",
                        theme_tokens=DEFAULT_THEME,
                    )
                )
                print("created tenant settings")

            admin = (
                await session.execute(select(User).where(User.email == ADMIN_EMAIL))
            ).scalar_one_or_none()
            if admin is None:
                admin = User(
                    email=ADMIN_EMAIL,
                    password_hash=hash_password(ADMIN_PASSWORD),
                    display_name="Admin",
                )
                session.add(admin)
                await session.flush()
                session.add(
                    Membership(
                        tenant_id=DEFAULT_TENANT_ID, user_id=admin.id, role="admin"
                    )
                )
                print(f"created admin {ADMIN_EMAIL}")
            else:
                print(f"admin {ADMIN_EMAIL} already present")
    await engine.dispose()
    print("seed complete")


if __name__ == "__main__":
    asyncio.run(seed())
