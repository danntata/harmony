"""PS-B: feature-flag retirement — runtime flip, both states, DoD.

The DoD: flipping the flag restores /markets fully without a deploy; the core
journey (a stub analysis) passes in BOTH flag states. Markets is retired by
default in personal mode.
"""

import json
import os
import urllib.request
import uuid

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — set HARMONY_INTEGRATION=1", allow_module_level=True)

from _tenants import provision_tenant  # noqa: E402  (after the skip guard)

TENANT = provision_tenant("flags")
ADMIN = {"email": "admin@harmonycapital.dev", "password": "harmony-admin-1"}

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


def _default_admin():
    """`/v1/public/theme` resolves DEFAULT_TENANT_ID until host-based tenant
    resolution lands, so a flag flip is only observable there. The flip tests
    therefore run against the default tenant on purpose."""
    return _req("POST", "/v1/auth/login", body=ADMIN)[1]["access_token"]


def test_markets_retired_by_default_and_public_theme_exposes_flags():
    # public theme (unauth) carries effective flags; markets off by default
    code, theme = _req("GET", "/v1/public/theme")
    assert code == 200
    assert theme["feature_flags"]["markets"] is False


def test_flag_flip_is_runtime_and_admin_only():
    token = _default_admin()
    try:
        # flip on → public theme reflects it with no restart
        code, _ = _req("PUT", "/v1/admin/flags", token,
                       {"flag": "markets", "enabled": True})
        assert code == 200
        _, theme = _req("GET", "/v1/public/theme")
        assert theme["feature_flags"]["markets"] is True
        # the markets data endpoint works in both states (code never removed)
        code, _ = _req("GET", "/v1/markets", token)
        assert code == 200
    finally:
        _req("PUT", "/v1/admin/flags", token, {"flag": "markets", "enabled": False})
    _, theme = _req("GET", "/v1/public/theme")
    assert theme["feature_flags"]["markets"] is False

    # unknown flag rejected; members can't flip
    code, _ = _req("PUT", "/v1/admin/flags", token,
                   {"flag": "nonsense", "enabled": True})
    assert code == 422
    code, _ = _req("PUT", "/v1/admin/flags", TENANT.token(),
                   {"flag": "markets", "enabled": True})
    assert code == 403


def test_core_journey_passes_in_both_flag_states():
    """Analysis launch (the core journey's entry) works regardless of the
    markets flag — the smoke DoD for both states."""
    # This half runs in the suite's own tenant: the flag is set per tenant and
    # the launch path is what is under test, not the public theme. It used to
    # tolerate a 429 from the shared tenant's concurrency cap; with a tenant to
    # itself there is no other traffic, so the launch must actually succeed.
    token = TENANT.admin_token
    for enabled in (True, False):
        code, _ = _req("PUT", "/v1/admin/flags", token, {"flag": "markets", "enabled": enabled})
        assert code == 200
        prefix = f"FLG{uuid.uuid4().hex[:3].upper()}"
        code, created = _req("POST", "/v1/analyses", token, {"ticker": prefix})
        assert code in (200, 201, 202), f"flag={enabled}: {code} {created}"
    _req("PUT", "/v1/admin/flags", token, {"flag": "markets", "enabled": False})
