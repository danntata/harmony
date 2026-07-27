"""VT-D Shadow Account integration: upload → diagnostics → adherence,
PII isolation (cross-user AND cross-tenant), GDPR delete."""

import json
import os
import subprocess
import time
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — set HARMONY_INTEGRATION=1", allow_module_level=True)

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")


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


def _sample_csv(n_pairs=8) -> str:
    """Deterministic journal exhibiting disposition + revenge patterns."""
    rows = ["symbol,side,units,entry,exit,open_time,close_time,pnl"]
    t0 = datetime.now(timezone.utc) - timedelta(days=40)
    for i in range(n_pairs):
        base = t0 + timedelta(days=i * 3)
        loss_close = base + timedelta(hours=100)  # losers held ~4 days
        rows.append(
            f"EURUSD,buy,10000,1.0850,1.0800,"
            f"{base:%Y-%m-%d %H:%M:%S},{loss_close:%Y-%m-%d %H:%M:%S},-50.0"
        )
        revenge_open = loss_close + timedelta(minutes=45)  # re-entry after loss
        rows.append(
            f"EURUSD,buy,10000,1.0800,1.0810,"
            f"{revenge_open:%Y-%m-%d %H:%M:%S},"
            f"{revenge_open + timedelta(hours=5):%Y-%m-%d %H:%M:%S},10.0"
        )
    return "\n".join(rows) + "\n"


def test_preview_detects_columns_without_persisting():
    token = _register()
    code, prev = _req("POST", "/v1/shadow/journals/preview", token,
                      {"csv_text": _sample_csv()})
    assert code == 200
    assert prev["detected_mapping"]["instrument"] == "symbol"
    assert prev["rows_parsed"] == 16 and len(prev["sample"]) == 5
    code, listing = _req("GET", "/v1/shadow/journals", token)
    assert listing["items"] == []  # preview persisted nothing


def test_consent_is_mandatory():
    token = _register()
    code, body = _req("POST", "/v1/shadow/journals", token,
                      {"csv_text": _sample_csv(), "consent": False})
    assert code == 422 and "consent" in body["detail"]


def test_upload_produces_profile_with_all_four_diagnostics():
    token = _register()
    code, up = _req("POST", "/v1/shadow/journals", token,
                    {"csv_text": _sample_csv(), "filename": "oanda.csv",
                     "consent": True})
    assert code == 201, up
    diags = up["profile"]["diagnostics"]
    assert set(diags) == {"disposition_effect", "overtrading",
                          "momentum_chasing", "anchoring"}
    assert diags["disposition_effect"]["detected"] is True
    assert diags["overtrading"]["detected"] is True
    # every diagnostic ships evidence, not just a verdict (wellbeing rule)
    for d in diags.values():
        assert "note" in d
    assert up["profile"]["win_rate"] == 0.5
    assert up["adherence"]["note"]
    # Completion notification landed in-app. The worker dispatches this
    # asynchronously, so a single read races it — under a full-suite run the
    # worker is saturated and the notification simply had not arrived yet.
    # Poll instead of asserting once.
    landed = False
    for _ in range(20):
        _, notifs = _req("GET", "/v1/notifications", token)
        if any("Shadow Account" in n["title"] for n in notifs.get("items", [])):
            landed = True
            break
        time.sleep(1)
    assert landed, "the journal-complete notification never arrived"
    # tenant-branded PDF export works and is a real PDF
    req = urllib.request.Request(
        f"{API}/v1/shadow/journals/{up['id']}/report.pdf",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req) as res:
        head = res.read(5)
        assert res.headers["Content-Type"] == "application/pdf"
        assert head == b"%PDF-"


def test_journal_is_owner_private_and_gdpr_deletable():
    owner = _register()
    _, up = _req("POST", "/v1/shadow/journals", owner,
                 {"csv_text": _sample_csv(), "consent": True})
    jid = up["id"]

    # same tenant, different user → invisible
    other = _register()
    code, _ = _req("GET", f"/v1/shadow/journals/{jid}", other)
    assert code == 404
    _, listing = _req("GET", "/v1/shadow/journals", other)
    assert all(item["id"] != jid for item in listing["items"])

    # different tenant → invisible (RLS)
    code, _ = _req("GET", f"/v1/shadow/journals/{jid}", _second_tenant_token())
    assert code == 404

    # GDPR delete removes upload + trades
    code, _ = _req("DELETE", f"/v1/shadow/journals/{jid}", owner)
    assert code == 204
    trades_left = _sql(
        f"SELECT count(*) FROM journal_trades WHERE upload_id = '{jid}'"
    )
    assert trades_left == "0"
    code, _ = _req("GET", f"/v1/shadow/journals/{jid}", owner)
    assert code == 404


def _sql(query: str) -> str:
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "harmony",
         "-d", "harmony", "-t", "-A", "-c", query],
        capture_output=True, text=True, check=True,
    )
    return out.stdout.strip()


def _second_tenant_token() -> str:
    """Same mechanism as test_tenant_isolation: provision a user in another
    tenant inside the api container and mint a token with the API's secret."""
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
