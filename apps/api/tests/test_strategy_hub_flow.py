"""SIH-A integration: ingest → draft spec → save → edit → tenant isolation.

Keyless (stub extractor). Binary adapters (PDF/OCR) are unit-covered; this
exercises the API + persistence + RLS with pasted Pine.
"""

import json
import os
import subprocess
import urllib.request
import uuid

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — set HARMONY_INTEGRATION=1", allow_module_level=True)

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")

ICT_PINE = """//@version=5
indicator("ICT Key Levels", overlay=true)
pdh = request.security(syminfo.tickerid, "D", high[1])
pdl = request.security(syminfo.tickerid, "D", low[1])
weeklyOpen = request.security(syminfo.tickerid, "W", open)
// London session. Enter on interaction with a key level and reject.
// Markets: Forex majors, Gold (XAUUSD), Indices (NAS100). Daily bias. RR 1:3.
"""


def _req(method, path, token=None, body=None):
    req = urllib.request.Request(
        f"{API}{path}",
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {})},
        method=method,
    )
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def _register() -> str:
    email = f"sh-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    _, body = _req("POST", "/v1/auth/register",
                   body={"email": email, "password": "pw123456"})
    return body["access_token"]


def test_preview_pine_extracts_draft_spec_without_persisting():
    token = _register()
    code, out = _req("POST", "/v1/strategy-hub/preview", token,
                     {"text": ICT_PINE, "filename": "ict.pine", "title": "ICT Levels"})
    assert code == 200, out
    assert out["source_kind"] == "pine"
    spec = out["draft_spec"]
    assert {"previous_day_high", "previous_day_low", "weekly_open"} <= set(spec["key_levels"])
    assert {"fx", "metal", "index"} <= set(spec["applicable_classes"])
    assert spec["entry_logic"] == "level_interaction"
    assert spec["rr_target"] == 3.0
    # nothing persisted by preview
    _, listing = _req("GET", "/v1/strategy-hub/specs", token)
    assert listing["items"] == []


def test_save_edit_and_version_bump():
    token = _register()
    code, spec = _req("POST", "/v1/strategy-hub/specs", token,
                      {"text": ICT_PINE, "filename": "ict.pine",
                       "title": "ICT Levels",
                       "overrides": {"rr_target": 2.5}})
    assert code == 201, spec
    assert spec["rr_target"] == 2.5            # operator correction applied
    assert spec["version"] == 1
    sid = spec["id"]

    # a human vets it → version bumps, needs_review clears
    code, edited = _req("PATCH", f"/v1/strategy-hub/specs/{sid}", token,
                        {"overrides": {"applicable_classes": ["fx", "metal"],
                                       "direction_bias": "htf_trend"}})
    assert code == 200
    assert edited["version"] == 2
    assert edited["needs_review"] is False
    assert edited["applicable_classes"] == ["fx", "metal"]

    _, got = _req("GET", f"/v1/strategy-hub/specs/{sid}", token)
    assert got["applicable_classes"] == ["fx", "metal"]


def test_sparse_paste_flags_needs_review():
    token = _register()
    code, spec = _req("POST", "/v1/strategy-hub/specs", token,
                      {"text": "I buy when it feels right.", "source_kind": "paste"})
    assert code == 201
    assert spec["needs_review"] is True
    assert spec["entry_logic"] == "discretionary"


def test_bad_input_rejected_cleanly():
    token = _register()
    code, _ = _req("POST", "/v1/strategy-hub/preview", token, {})  # neither text nor file
    assert code == 422
    code, _ = _req("POST", "/v1/strategy-hub/preview", token,
                   {"file_b64": "!!!not base64!!!", "filename": "x.pdf"})
    assert code == 422


def test_spec_is_tenant_isolated():
    owner = _register()
    _, spec = _req("POST", "/v1/strategy-hub/specs", owner,
                   {"text": ICT_PINE, "filename": "ict.pine"})
    sid = spec["id"]
    other = _second_tenant_token()
    code, _ = _req("GET", f"/v1/strategy-hub/specs/{sid}", other)
    assert code == 404
    _, listing = _req("GET", "/v1/strategy-hub/specs", other)
    assert all(i["id"] != sid for i in listing["items"])


def _second_tenant_token() -> str:
    email = f"iso-sh-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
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
