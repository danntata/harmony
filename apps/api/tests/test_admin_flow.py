"""Admin panel integration: RBAC, branding, roles, keys, templates, audit.

Needs the live compose stack + seeded admin: HARMONY_INTEGRATION=1 pytest ...

This is the one suite that deliberately runs against the **default** tenant.
`GET /v1/public/theme` resolves `DEFAULT_TENANT_ID` until host-based tenant
resolution lands, so the branding→public-theme roundtrip has to be exercised
there. Every other suite now provisions its own tenant (`_tenants.py`), which
is what makes running here safe: nothing else writes this tenant's config.
"""

import json
import os
import time
import urllib.request
import uuid

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — set HARMONY_INTEGRATION=1", allow_module_level=True)

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")
MAILHOG = os.environ.get("HARMONY_MAILHOG_URL", "http://localhost:8025")
ADMIN = {"email": "admin@harmonycapital.dev", "password": "harmony-admin-1"}


def _req(method, path, token=None, body=None, base=API):
    req = urllib.request.Request(
        f"{base}{path}",
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
        method=method,
    )
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


@pytest.fixture(scope="module")
def admin_token():
    status, body = _req("POST", "/v1/auth/login", body=ADMIN)
    assert status == 200
    return body["access_token"]


@pytest.fixture()
def member():
    email = f"adm-m-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    _, body = _req("POST", "/v1/auth/register", body={"email": email, "password": "pw123456"})
    return email, body["access_token"]


def test_member_cannot_touch_admin(member):
    _, token = member
    for method, path in [
        ("GET", "/v1/admin/users"),
        ("PUT", "/v1/admin/branding"),
        ("GET", "/v1/admin/audit-log"),
    ]:
        status, _ = _req(method, path, token, {} if method == "PUT" else None)
        assert status == 403, f"{path} not admin-gated"


def test_branding_roundtrip_reflects_in_public_theme(admin_token):
    status, original = _req("GET", "/v1/admin/branding", admin_token)
    assert status == 200
    # The restore MUST be in a finally. Without one, a failing assertion left
    # this tenant renamed "Aurelius Wealth" for every later run and for anyone
    # using the dev stack — the rename outlived the failure that caused it.
    try:
        status, _ = _req("PUT", "/v1/admin/branding", admin_token, {
            "brand_name": "Aurelius Wealth",
            "theme_tokens": {"--gold": "#8a6d3b", "not-a-var": "ignored"},
        })
        assert status == 200
        _, theme = _req("GET", "/v1/public/theme")
        assert theme["brand_name"] == "Aurelius Wealth"
        assert theme["theme_tokens"] == {"--gold": "#8a6d3b"}  # non --vars filtered
    finally:
        _req("PUT", "/v1/admin/branding", admin_token, original)


def test_branding_rejects_non_colour_token_values(admin_token):
    """Theme tokens are rendered into a <style> block by the shell, so a value
    that is not a colour is CSS injection. This endpoint used to accept
    `red;}body{display:none` — under 60 characters, key starts with `--` — and
    the shell wrote it through verbatim.

    Admin-only, so not a privilege boundary. But an admin should not be able to
    hide the legal disclaimer or overlay the page through a branding field, and
    the value should never reach the database in the first place.
    """
    status, original = _req("GET", "/v1/admin/branding", admin_token)
    assert status == 200
    try:
        status, _ = _req("PUT", "/v1/admin/branding", admin_token, {
            "brand_name": original.get("brand_name") or "Harmony Capital",
            "theme_tokens": {
                "--gold": "#b08a3e",                     # a real colour, kept
                "--accent": "red;}body{display:none",    # injection, dropped
                "--x": "url(https://evil.example/x)",    # exfil, dropped
                "--y": "expression(alert(1))",           # legacy IE, dropped
            },
        })
        assert status == 200
        _, stored = _req("GET", "/v1/admin/branding", admin_token)
        assert stored["theme_tokens"] == {"--gold": "#b08a3e"}, stored["theme_tokens"]
        # and nothing hostile reaches the public surface either
        _, theme = _req("GET", "/v1/public/theme")
        for value in theme["theme_tokens"].values():
            assert "}" not in value and "url(" not in value and "(" not in value.replace(
                "rgb(", "").replace("rgba(", "").replace("hsl(", "").replace("hsla(", "")
    finally:
        _req("PUT", "/v1/admin/branding", admin_token, original)


def test_role_change_and_self_demotion_guard(admin_token, member):
    email, member_token = member
    _, users = _req("GET", "/v1/admin/users", admin_token)
    target = next(u for u in users["items"] if u["email"] == email)
    status, _ = _req("PUT", f"/v1/admin/users/{target['user_id']}/role",
                     admin_token, {"role": "viewer"})
    assert status == 200
    # Identify self by id, never by scanning the list for "an admin": that only
    # resolved to the caller while exactly one admin existed. A stack where the
    # first registered account became admin (the fresh-deploy path) *and* the
    # seed ran has two, and the scan then demoted the other one — a clean 200,
    # so the guard this test exists to prove was never exercised. Same shape as
    # the untenanted `execution_configs LIMIT 1` read in the bug log.
    _, whoami = _req("GET", "/v1/auth/me", admin_token)
    status, _ = _req("PUT", f"/v1/admin/users/{whoami['id']}/role",
                     admin_token, {"role": "member"})
    assert status == 422  # cannot change own role


def test_provider_keys_write_only_encrypted(admin_token):
    status, body = _req("PUT", "/v1/admin/provider-keys", admin_token,
                        {"provider": "polygon", "key": "sk-test-abcd1234"})
    assert status == 200 and body["key_last4"] == "1234"
    _, listing = _req("GET", "/v1/admin/provider-keys", admin_token)
    row = next(i for i in listing["items"] if i["provider"] == "polygon")
    assert row["key_last4"] == "1234"
    assert "key" not in row and "encrypted_key" not in row  # write-only
    status, _ = _req("DELETE", "/v1/admin/provider-keys/polygon", admin_token)
    assert status == 204


def test_template_override_lands_in_email(admin_token):
    status, _ = _req("PUT", "/v1/admin/templates", admin_token, {
        "notif_type": "analysis_complete",
        "title_tmpl": "[MEMO] {ticker} verdict from {brand_name}",
        "body_tmpl": "{action} at {confidence}% confidence.",
    })
    assert status == 200
    # unknown variable rejected
    status, _ = _req("PUT", "/v1/admin/templates", admin_token, {
        "notif_type": "analysis_complete",
        "title_tmpl": "{hacker}", "body_tmpl": "x",
    })
    assert status == 422

    email = f"tmpl-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    _, reg = _req("POST", "/v1/auth/register", body={"email": email, "password": "pw123456"})
    token = reg["access_token"]
    ticker = f"TM{uuid.uuid4().hex[:3].upper()}"
    _, created = _req("POST", "/v1/analyses", token, {"ticker": ticker})
    deadline = time.time() + 90
    while time.time() < deadline:
        _, a = _req("GET", f"/v1/analyses/{created['id']}", token)
        if a["status"] in ("completed", "failed"):
            break
        time.sleep(2)

    deadline = time.time() + 20
    subject = None
    while time.time() < deadline and subject is None:
        _, mail = _req("GET", f"/api/v2/search?kind=to&query={email}", base=MAILHOG)
        items = mail.get("items", [])
        if items:
            subject = items[0]["Content"]["Headers"]["Subject"][0]
        time.sleep(1)
    assert subject is not None and subject.startswith(f"[MEMO] {ticker}")

    _req("DELETE", "/v1/admin/templates/analysis_complete", admin_token)


def test_audit_log_records_and_is_insert_only(admin_token):
    _, log = _req("GET", "/v1/admin/audit-log", admin_token)
    actions = [i["action"] for i in log["items"]]
    assert "branding.updated" in actions
    assert "provider_key.set" in actions
    assert "template.updated" in actions

    # immutability enforced at the DB grant level for the app role
    import subprocess

    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", "psql",
         "-U", "harmony_app", "-d", "harmony", "-c", "DELETE FROM audit_log"],
        capture_output=True, text=True,
        env={**os.environ, "PGPASSWORD": os.environ.get("PG_APP_PASSWORD", "harmony_app_dev")},
    )
    assert "permission denied" in (out.stderr + out.stdout).lower()
