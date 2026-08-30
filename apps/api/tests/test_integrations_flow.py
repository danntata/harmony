"""PS-A integration: registry save → hot-reload in a DIFFERENT container,
status/wizard, admin gating, test-button error handling.

The hot-reload DoD is proven for real: a key saved via the API is resolved by
the WORKER container's in-process resolver (registry value wins over env)
without any restart.
"""

import json
import os
import subprocess
import urllib.request
import uuid

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — set HARMONY_INTEGRATION=1", allow_module_level=True)

from _tenants import provision_tenant  # noqa: E402  (after the skip guard)

TENANT = provision_tenant("intg")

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


def _admin():
    return TENANT.admin_token


def _member():
    return TENANT.token()


def _requires_key(slug: str) -> None:
    """Skip when `slug` has no key on the stack under test.

    `.env.example` ships every provider key blank, so `cp .env.example .env`
    — the documented fresh-clone path — produces a stack that cannot exercise
    anything downstream of a real provider. Assertions that need one say so
    and skip, rather than failing in a way that reads like a product bug.
    """
    _, body = _req("GET", "/v1/admin/integrations", _admin())
    entry = next((i for i in body["items"] if i["slug"] == slug), None)
    if entry is None or not entry["configured"]:
        pytest.skip(f"{slug} has no key on this stack — set it in .env or via "
                    f"Admin → Integrations to exercise this (docs/testing.md)")


def test_catalog_lists_with_status_and_is_admin_only():
    token = _admin()
    code, body = _req("GET", "/v1/admin/integrations", token)
    assert code == 200
    slugs = {i["slug"] for i in body["items"]}
    assert {"alpha_vantage", "twelvedata", "vt_api_auth", "anthropic",
            "oanda_practice", "fincept_keys"} <= slugs
    # members are locked out
    code, _ = _req("GET", "/v1/admin/integrations", _member())
    assert code == 403


def test_env_provided_key_reports_source_env():
    _requires_key("alpha_vantage")
    _, body = _req("GET", "/v1/admin/integrations", _admin())
    av = next(i for i in body["items"] if i["slug"] == "alpha_vantage")
    assert av["source"] == "env"


def test_save_wins_over_env_in_the_worker_without_restart():
    """The DoD: save via API → the WORKER's resolver returns the saved value
    (not the env var) with zero restarts. Then clear → env fallback resumes."""
    token = _admin()
    sentinel = f"registry-{uuid.uuid4().hex[:10]}"
    code, saved = _req("PUT", "/v1/admin/integrations/twelvedata", token,
                       {"value": sentinel})
    assert code == 200 and saved["value_last4"] == sentinel[-4:]

    probe = (
        "import asyncio, os, redis.asyncio as aioredis\n"
        "from harmony_core.integrations import resolve\n"
        "async def go():\n"
        "    r = aioredis.from_url(os.environ['REDIS_URL'], decode_responses=True)\n"
        "    print(await resolve(r, 'twelvedata'))\n"
        "asyncio.run(go())\n"
    )
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "worker", "python", "-c", probe],
        capture_output=True, text=True, check=True,
    )
    assert out.stdout.strip().splitlines()[-1] == sentinel, out.stderr[:300]

    # plaintext must not appear in redis (ciphertext only)
    raw = subprocess.run(
        ["docker", "compose", "exec", "-T", "redis", "redis-cli",
         "GET", "integration:twelvedata"],
        capture_output=True, text=True, check=True,
    ).stdout
    assert sentinel not in raw and raw.strip(), "redis must hold ciphertext"

    # clear → env fallback resumes in the worker
    code, _ = _req("DELETE", "/v1/admin/integrations/twelvedata", token)
    assert code == 204
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "worker", "python", "-c", probe],
        capture_output=True, text=True, check=True,
    )
    env_value = out.stdout.strip().splitlines()[-1]
    assert env_value != sentinel  # back to env (or 'None' if unset)


def test_wizard_status_reflects_registry():
    token = _admin()
    code, status = _req("GET", "/v1/admin/integrations/status", token)
    assert code == 200
    assert status["required_total"] >= 3
    assert status["required_ready"] <= status["required_total"]
    assert isinstance(status["green"], bool)


def test_test_button_reports_specific_errors():
    token = _admin()
    # a knowably-bad key → ok:false with a specific error, never a 500
    _req("PUT", "/v1/admin/integrations/twelvedata", token,
         {"value": "definitely-not-a-key"})
    code, result = _req("POST", "/v1/admin/integrations/twelvedata/test", token)
    assert code == 200
    assert result["ok"] is False and result["error"]
    _req("DELETE", "/v1/admin/integrations/twelvedata", token)
    # pointer entries refuse saves with an explanation
    code, body = _req("PUT", "/v1/admin/integrations/oanda_practice", token,
                      {"value": "x"})
    assert code == 422 and "managed elsewhere" in body["detail"]
    # unknown slug 404s
    code, _ = _req("PUT", "/v1/admin/integrations/nonsense", token, {"value": "x"})
    assert code == 404


def test_degradation_matrix_blocks_the_right_launch():
    """DoD (blocking half): with Twelve Data absent and STRICT on, an M15
    EURUSD launch is blocked with the actionable message. Toggled via the api
    container's env at runtime. The pass-through half needs a real key and
    lives in the test below."""
    token = _admin()
    # ensure Twelve Data is absent (registry cleared; .env has no real key)
    _req("DELETE", "/v1/admin/integrations/twelvedata", token)
    _set_strict("1")
    try:
        code, body = _req("POST", "/v1/analyses", token,
                          {"ticker": "EURUSD", "timeframe": "15m"})
        assert code == 422, body
        assert "Twelve Data" in body["detail"] and "Admin" in body["detail"]
    finally:
        _set_strict("0")


def test_degradation_matrix_leaves_a_satisfied_launch_alone():
    """DoD (pass-through half): a D1 equity run needs Alpha Vantage, so with
    that key present STRICT must not block it. Splitting this out keeps the
    blocking half above running on a keyless clone instead of taking it down
    with the assertion that a key exists."""
    _requires_key("alpha_vantage")
    token = _admin()
    _set_strict("1")
    try:
        code, _ = _req("POST", "/v1/analyses", token,
                       {"ticker": "AAPL", "timeframe": "1d"})
        assert code in (200, 201, 202)
    finally:
        _set_strict("0")


def _set_strict(value: str) -> None:
    # the endpoint honors a redis flag too (hot-toggle, no restart)
    action = ["SET", "config:strict_data", value] if value == "1" else \
        ["DEL", "config:strict_data"]
    subprocess.run(["docker", "compose", "exec", "-T", "redis", "redis-cli", *action],
                   capture_output=True, check=True)


def test_generate_returns_internal_token():
    token = _admin()
    code, body = _req("POST", "/v1/admin/integrations/operator_token/generate", token)
    assert code == 200 and len(body["token"]) >= 32 and body["note"]
    # non-generateable entries refuse
    code, _ = _req("POST", "/v1/admin/integrations/twelvedata/generate", token)
    assert code == 422
