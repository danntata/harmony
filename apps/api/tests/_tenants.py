"""Per-suite tenants.

## The problem this exists to solve

`POST /v1/auth/register` puts every new user into the *same* default tenant.
That is the product's scaffold, not an accident — host-based tenant resolution
arrives with custom domains (TASKS.md phase 2) — but it means every integration
suite has, until now, been writing into one shared tenant.

Tenant-wide state is not small: branding and theme tokens, feature flags, the
LLM config, execution caps and the per-day execution counter, retention,
notification templates and the daily notification cap, the analysis concurrency
limit, the bench quota. A suite that writes any of those changes what every
other suite reads.

Two gate failures came from exactly this, and both were patched at the symptom:

  * `test_fuzz_flow` throws malformed bodies at every write route. One of them
    lands on `/v1/admin/branding` and sticks, which broke `test_branding_
    roundtrip`. The patch was to snapshot and restore the shared settings.
  * `test_flags_flow` hits a 429 from the shared tenant's concurrency cap and
    carries a comment explaining why that is fine.

Neither is fine. A suite should not be able to observe another suite at all.
This module gives each one its own tenant.

## Using it

    from _tenants import provision_tenant

    TENANT = provision_tenant("shadow")          # module level: one per suite

    def _register() -> str:
        return TENANT.member().token             # was: POST /v1/auth/register

`TENANT.admin_token` is an admin **of that tenant**, so admin routes can be
exercised without touching the seeded default admin.

Provisioning is lazy: the module-level call costs nothing, and the container
round-trip happens the first time a suite actually asks for a token. Collecting
thirty modules therefore does not open thirty tenants.

## Why it shells into the container

There is no API for creating a tenant — deliberately; tenants are provisioned by
an operator, not self-served. So the rows go in directly through the api
container, which already has the models, the database URL and the token secret.
Members are minted in batches because each `docker compose exec` costs about a
second and some suites need a dozen users.

## What still belongs to the default tenant

`/v1/public/theme` resolves `DEFAULT_TENANT_ID` until host-based resolution
lands, so `test_admin_flow`'s branding→public-theme assertion genuinely tests
the default tenant and stays there. It is now the only suite that writes to it.
"""

from __future__ import annotations

import json
import subprocess
import uuid
from dataclasses import dataclass

PASSWORD = "pw123456"  # every provisioned user shares it; these are throwaways

_BATCH = 6  # members minted per container round-trip


def _run(script: str) -> dict:
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "api", "python", "-c", script],
        capture_output=True, text=True, check=True,
    )
    # Some paths print warnings first; the payload is the last JSON line.
    for line in reversed(out.stdout.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            return json.loads(line)
    raise AssertionError(
        f"no JSON payload from provisioning:\nstdout: {out.stdout}\nstderr: {out.stderr}"
    )


_PREAMBLE = """
import asyncio, json, uuid
from harmony_core.db import make_engine, make_session_factory
from harmony_core.models import Membership, Tenant, TenantSettings, User
from harmony_api.auth import AuthContext, create_token, hash_password

PW = hash_password({password!r})

def mint(user_id, tenant_id, role):
    return create_token(AuthContext(user_id=user_id, tenant_id=tenant_id, role=role))
"""


@dataclass(frozen=True)
class Member:
    email: str
    user_id: str
    token: str
    password: str = PASSWORD


class TestTenant:
    """A real tenant, isolated from the default one and from every other suite.

    Nothing is created until the first token is requested.
    """

    def __init__(self, prefix: str, brand_name: str | None):
        self._prefix = prefix
        self._brand = brand_name
        self._pool: list[Member] = []
        self._id: str | None = None
        self._slug: str | None = None
        self._admin: Member | None = None

    # ---- lazy provisioning ------------------------------------------------

    def _ensure(self) -> None:
        if self._id is not None:
            return
        slug = f"{self._prefix}-{uuid.uuid4().hex[:8]}"
        name = self._brand or slug
        admin_email = f"{slug}-admin@harmonycapital.dev"
        script = _PREAMBLE.format(password=PASSWORD) + f"""
async def go():
    engine = make_engine(); factory = make_session_factory(engine)
    async with factory() as s:
        async with s.begin():
            t = Tenant(id=uuid.uuid4(), slug={slug!r}, name={name!r})
            s.add(t); await s.flush()
            s.add(TenantSettings(tenant_id=t.id, brand_name={name!r}, theme_tokens={{}}))
            u = User(email={admin_email!r}, password_hash=PW, display_name="Suite admin")
            s.add(u); await s.flush()
            s.add(Membership(tenant_id=t.id, user_id=u.id, role="admin"))
            print(json.dumps({{"tenant_id": str(t.id), "slug": t.slug,
                              "admin": {{"email": {admin_email!r}, "user_id": str(u.id),
                                        "token": mint(u.id, t.id, "admin")}}}}))
    await engine.dispose()

asyncio.run(go())
"""
        payload = _run(script)
        self._id = payload["tenant_id"]
        self._slug = payload["slug"]
        self._admin = Member(**payload["admin"])

    # ---- accessors --------------------------------------------------------

    @property
    def tenant_id(self) -> str:
        self._ensure()
        assert self._id is not None
        return self._id

    @property
    def slug(self) -> str:
        self._ensure()
        assert self._slug is not None
        return self._slug

    @property
    def admin(self) -> Member:
        self._ensure()
        assert self._admin is not None
        return self._admin

    @property
    def admin_token(self) -> str:
        return self.admin.token

    @property
    def admin_email(self) -> str:
        return self.admin.email

    def member(self) -> Member:
        """A fresh member of this tenant. Never returns the same one twice."""
        if not self._pool:
            self._pool.extend(self._mint(_BATCH))
        return self._pool.pop()

    def token(self) -> str:
        """Convenience for the common `_register()` shape."""
        return self.member().token

    def members(self, n: int) -> list[Member]:
        return [self.member() for _ in range(n)]

    # ---- internals --------------------------------------------------------

    def _mint(self, n: int) -> list[Member]:
        tid = self.tenant_id
        emails = [
            f"{self.slug}-m{uuid.uuid4().hex[:8]}@harmonycapital.dev" for _ in range(n)
        ]
        script = _PREAMBLE.format(password=PASSWORD) + f"""
async def go():
    engine = make_engine(); factory = make_session_factory(engine)
    out = []
    tid = uuid.UUID({tid!r})
    async with factory() as s:
        async with s.begin():
            for email in {emails!r}:
                u = User(email=email, password_hash=PW)
                s.add(u); await s.flush()
                s.add(Membership(tenant_id=tid, user_id=u.id, role="member"))
                out.append({{"email": email, "user_id": str(u.id),
                            "token": mint(u.id, tid, "member")}})
    await engine.dispose()
    print(json.dumps({{"members": out}}))

asyncio.run(go())
"""
        return [Member(**m) for m in _run(script)["members"]]


def provision_tenant(prefix: str, *, brand_name: str | None = None) -> TestTenant:
    """Declare an isolated tenant for a suite. Nothing happens until first use.

    `prefix` only shapes the slug, so a stray row is traceable to the suite that
    made it. `TenantSettings` is created alongside the tenant — a tenant without
    that row is not one the admin routes have ever met in production.
    """
    return TestTenant(prefix, brand_name)
