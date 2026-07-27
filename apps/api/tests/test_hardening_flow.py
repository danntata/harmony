"""Phase 12 integration: authz fuzz, MFA, GDPR export/delete, compliance.

Needs the live compose stack: HARMONY_INTEGRATION=1 pytest ...
"""

import json
import os
import urllib.request
import uuid

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — set HARMONY_INTEGRATION=1", allow_module_level=True)

from _tenants import PASSWORD, provision_tenant  # noqa: E402  (after the skip guard)

TENANT = provision_tenant("hard")

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")
WEB = os.environ.get("HARMONY_WEB_URL", "http://localhost:3000")

PUBLIC_PATHS = {
    "/healthz",
    "/v1/auth/register",
    "/v1/auth/login",
    "/v1/public/theme",
}


def _req(method, path, token=None, body=None, base=API, raw_token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if raw_token:
        headers["Authorization"] = raw_token
    req = urllib.request.Request(
        f"{base}{path}",
        data=json.dumps(body).encode() if body is not None else None,
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, res.read(), {k.lower(): v for k, v in res.headers.items()}
    except urllib.error.HTTPError as e:
        return e.code, e.read(), {k.lower(): v for k, v in e.headers.items()}


def _register():
    # The MFA and GDPR tests log in with this address, so the email and the
    # token have to belong to the same user — hence `member()` rather than two
    # independent values. Provisioned users share `_tenants.PASSWORD`.
    m = TENANT.member()
    return m.email, m.token


# ── authz fuzz: every non-public route must reject anonymous callers ────


def _openapi_routes() -> list[tuple[str, str]]:
    _, raw, _ = _req("GET", "/openapi.json")
    spec = json.loads(raw)
    routes = []
    for path, methods in spec["paths"].items():
        for method in methods:
            if method.upper() in ("GET", "POST", "PUT", "DELETE", "PATCH"):
                routes.append((method.upper(), path))
    return routes


def test_every_route_is_auth_gated_or_explicitly_public():
    unguarded = []
    for method, path in _openapi_routes():
        if path in PUBLIC_PATHS:
            continue
        concrete = path
        for param in ("analysis_id", "backtest_id", "holding_id", "user_id"):
            concrete = concrete.replace("{" + param + "}", str(uuid.uuid4()))
        concrete = concrete.replace("{ticker}", "NVDA")
        concrete = concrete.replace("{provider}", "polygon")
        concrete = concrete.replace("{notif_type}", "signal")
        status, _, _ = _req(method, concrete, body={} if method in ("POST", "PUT") else None)
        if status not in (401,):
            unguarded.append((method, path, status))
    assert not unguarded, f"routes reachable without auth: {unguarded}"


def test_admin_routes_reject_members():
    _, token = _register()
    forbidden = []
    for method, path in _openapi_routes():
        if not path.startswith("/v1/admin"):
            continue
        concrete = path.replace("{user_id}", str(uuid.uuid4()))
        concrete = concrete.replace("{provider}", "polygon")
        concrete = concrete.replace("{notif_type}", "signal")
        status, _, _ = _req(method, concrete, token=token,
                            body={} if method in ("POST", "PUT") else None)
        if status != 403:
            forbidden.append((method, path, status))
    assert not forbidden, f"admin routes not member-proof: {forbidden}"


def test_malformed_tokens_rejected():
    for bad in (
        "Bearer garbage",
        "Bearer eyJhbGciOiJub25lIn0.eyJzdWIiOiJ4In0.",  # alg=none
        "Basic dXNlcjpwYXNz",
    ):
        status, _, _ = _req("GET", "/v1/analyses", raw_token=bad)
        assert status == 401, f"{bad[:20]} accepted"


# ── security headers ────────────────────────────────────────────────────


def test_api_security_headers():
    _, _, headers = _req("GET", "/healthz")
    assert headers.get("x-content-type-options") == "nosniff"
    assert headers.get("x-frame-options") == "DENY"
    assert "referrer-policy" in headers


def test_web_csp_headers_and_disclaimer():
    for path in ("/", "/legal"):
        _, raw, headers = _req("GET", path, base=WEB)
        assert "content-security-policy" in headers, f"CSP missing on {path}"
        # PS-E: same-origin framing is allowed (Journey drawer embeds our own
        # surfaces); cross-origin clickjacking stays blocked.
        assert "frame-ancestors 'self'" in headers["content-security-policy"]
        assert "'none'" not in headers["content-security-policy"].split("frame-ancestors")[1][:12]
        assert b"does not provide investment advice" in raw, f"disclaimer missing on {path}"
    _, raw, _ = _req("GET", "/legal", base=WEB)
    assert b"not a registered investment adviser" in raw
    assert b"cannot execute trades" in raw


# ── compliance: zero order-execution surface ────────────────────────────


def test_no_live_order_execution_routes():
    """Release gate (amended by the VT-B addendum): PAPER execution routes are
    a product feature; anything money-movement-shaped or live-trading-shaped
    stays banned. The paper-only guarantee itself is enforced structurally in
    harmony_core.execution and asserted by test_execution_unit.py."""
    # demo/paper execution surface, two-tap + kill switch + portfolio (VT-B)
    allowed = (
        "/v1/execution/",
        "/v1/ideas/{signal_id}/execute",
        "/v1/admin/execution-config",
        "/v1/admin/paper/evaluate",
    )
    banned = ("order", "execute", "buy", "sell", "transfer", "withdraw",
              "deposit", "live")
    offenders = [
        (m, p) for m, p in _openapi_routes()
        if any(term in p.lower() for term in banned)
        and not any(p.startswith(pre) or p == pre.rstrip("/") for pre in allowed)
    ]
    assert not offenders, f"live-execution-shaped routes found: {offenders}"


# ── MFA ─────────────────────────────────────────────────────────────────


def test_mfa_full_cycle():
    import pyotp

    email, token = _register()
    _, raw, _ = _req("POST", "/v1/auth/mfa/setup", token=token)
    setup = json.loads(raw)
    assert setup["otpauth_uri"].startswith("otpauth://totp/")
    totp = pyotp.TOTP(setup["secret"])

    status, _, _ = _req("POST", "/v1/auth/mfa/enable", token=token,
                        body={"code": totp.now()})
    assert status == 204

    # password alone no longer suffices
    status, raw, _ = _req("POST", "/v1/auth/login",
                          body={"email": email, "password": PASSWORD})
    assert status == 401 and json.loads(raw)["detail"] == "mfa_required"
    status, _, _ = _req("POST", "/v1/auth/login",
                        body={"email": email, "password": PASSWORD,
                              "mfa_code": "000000"})
    assert status == 401
    status, raw, _ = _req("POST", "/v1/auth/login",
                          body={"email": email, "password": PASSWORD,
                                "mfa_code": totp.now()})
    assert status == 200 and "access_token" in json.loads(raw)

    status, _, _ = _req("POST", "/v1/auth/mfa/disable", token=token,
                        body={"code": totp.now()})
    assert status == 204


# ── GDPR: export + delete + token revocation ────────────────────────────


def test_gdpr_export_delete_and_revocation():
    email, token = _register()
    _req("PUT", "/v1/watchlist/GDPR", token=token)

    status, raw, _ = _req("GET", "/v1/me/export", token=token)
    assert status == 200
    export = json.loads(raw)
    assert export["format"] == "harmony-export-v1"
    assert export["user"]["email"] == email
    assert "GDPR" in export["watchlist"]

    status, _, _ = _req("POST", "/v1/me/delete", token=token,
                        body={"password": "wrong-password"})
    assert status == 403

    status, _, _ = _req("POST", "/v1/me/delete", token=token,
                        body={"password": PASSWORD})
    assert status == 204

    # the still-unexpired JWT must be revoked
    status, _, _ = _req("GET", "/v1/analyses", token=token)
    assert status == 401
    # and the account is gone
    status, _, _ = _req("POST", "/v1/auth/login",
                        body={"email": email, "password": PASSWORD})
    assert status == 401


# ── first-run bootstrap: the window must close after one account ────────


def test_registration_does_not_grant_admin_once_a_tenant_is_claimed():
    """A fresh deployment has no tenant and no users, and used to answer 503
    on register — the app served, and nobody could get in without shelling
    into the container. `register` now creates the default tenant and makes
    the FIRST account its admin, so a deployment is reachable from the
    browser alone.

    The risk that introduces is the one this asserts against: every later
    signup must be an ordinary member, and must be refused by admin routes.
    A regression here would hand the desk to anyone who registers.
    """
    email = f"claim-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    status, raw, _ = _req("POST", "/v1/auth/register",
                          body={"email": email, "password": PASSWORD})
    assert status == 201
    body = json.loads(raw)
    assert body["role"] == "member", "a later signup was granted admin"

    token = body["access_token"]
    for method, path in (("GET", "/v1/admin/users"),
                         ("PUT", "/v1/admin/branding"),
                         ("PUT", "/v1/admin/flags"),
                         ("GET", "/v1/admin/audit-log")):
        status, _, _ = _req(method, path, token=token,
                            body={} if method == "PUT" else None)
        assert status == 403, f"{path} reachable by a plain member"
