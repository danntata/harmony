"""Tenant isolation integration test (Phase 2 DoD).

Runs against the live compose stack (postgres RLS + api). Skipped unless
HARMONY_INTEGRATION=1 — locally: `docker compose up -d && make seed &&
HARMONY_INTEGRATION=1 pytest apps/api/tests/test_tenant_isolation.py`.

Proves tenant A cannot read tenant B's analyses via any endpoint, even though
both requests hit the same API and database.
"""

import os
import uuid

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — set HARMONY_INTEGRATION=1", allow_module_level=True)

import asyncio
import json
import urllib.request

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")


def _post(path: str, body: dict, token: str | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(
        f"{API}{path}",
        data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, json.loads(res.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def _get(path: str, token: str | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(
        f"{API}{path}",
        headers={"Authorization": f"Bearer {token}"} if token else {},
    )
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, json.loads(res.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def _register(email: str) -> str:
    status, body = _post("/v1/auth/register", {"email": email, "password": "pw123456"})
    assert status in (201, 409)
    if status == 409:
        status, body = _post("/v1/auth/login", {"email": email, "password": "pw123456"})
        assert status == 200
    return body["access_token"]


def _make_second_tenant_token() -> str:
    """Provision a user in a *different* tenant directly in the DB (no API
    surface for tenant creation yet), then mint a token via the API secret."""
    import subprocess

    email = f"iso-b-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    script = f"""
import asyncio, uuid
from harmony_core.db import make_engine, make_session_factory
from harmony_core.models import Membership, Tenant, User
from harmony_api.auth import AuthContext, create_token, hash_password

async def go():
    engine = make_engine(); factory = make_session_factory(engine)
    async with factory() as s:
        async with s.begin():
            t = Tenant(id=uuid.uuid4(), slug="iso-" + uuid.uuid4().hex[:8], name="Tenant B")
            s.add(t); await s.flush()
            u = User(email="{email}", password_hash=hash_password("pw123456"))
            s.add(u); await s.flush()
            s.add(Membership(tenant_id=t.id, user_id=u.id, role="member"))
            print(create_token(AuthContext(user_id=u.id, tenant_id=t.id, role="member")))
    await engine.dispose()

asyncio.run(go())
"""
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "api", "python", "-c", script],
        capture_output=True, text=True, check=True,
    )
    return out.stdout.strip().splitlines()[-1]


def test_unauthenticated_requests_rejected():
    status, _ = _post("/v1/analyses", {"ticker": "NVDA"})
    assert status == 401
    status, _ = _get("/v1/analyses")
    assert status == 401


def test_cross_tenant_isolation():
    token_a = _register(f"iso-a-{uuid.uuid4().hex[:8]}@harmonycapital.dev")
    token_b = _make_second_tenant_token()

    status, created = _post("/v1/analyses", {"ticker": "ISOA"}, token_a)
    assert status == 202
    analysis_id = created["id"]

    # Tenant A sees it; tenant B must not — by id, in lists, or via SSE replay.
    status, _ = _get(f"/v1/analyses/{analysis_id}", token_a)
    assert status == 200
    status, _ = _get(f"/v1/analyses/{analysis_id}", token_b)
    assert status == 404
    _, listing = _get("/v1/analyses", token_b)
    assert analysis_id not in [item["id"] for item in listing.get("items", [])]
    status, _ = _get(f"/v1/analyses/{analysis_id}/events?access_token={token_b}")
    assert status == 404
