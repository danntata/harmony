"""PS-F — write-endpoint fuzz: every POST/PUT/PATCH must reject malformed input
with a handled 4xx, never a 5xx. Guards against unvalidated inputs reaching the
DB/engine and 500-ing (malformed symbols, out-of-range numbers, bad timeframes,
oversized strings, wrong types).
"""

import json
import os
import urllib.request
import uuid

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — needs API", allow_module_level=True)

from _tenants import provision_tenant  # noqa: E402  (after the skip guard)

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")

# Malformed bodies thrown at every write route. Each should yield a handled
# 4xx (422 validation / 400 / 404 / 409), never a 5xx.
FUZZ_BODIES = [
    {},
    {"ticker": "'; DROP TABLE signals;--", "timeframe": "1y", "confidence": 42},
    {"ticker": "", "timeframe": "", "rating": -999, "confidence": "not-a-number"},
    {"ticker": "X" * 5000, "timeframe": "4h", "units": -1e18},
    {"symbol": ["array", "not", "string"], "enabled": "maybe"},
    {"name": None, "query": {"nested": "object"}, "pinned": "yes"},
    {"flag": "\x00\x01", "value": float("1e308")},
    {"rating": 2**63, "confidence": -5, "timeframe": "13m"},
]

# path params → concrete (nonexistent-but-well-formed) values
PARAMS = {
    "analysis_id": str(uuid.uuid4()), "backtest_id": str(uuid.uuid4()),
    "holding_id": str(uuid.uuid4()), "user_id": str(uuid.uuid4()),
    "signal_id": str(uuid.uuid4()), "preset_id": str(uuid.uuid4()),
    "scan_id": str(uuid.uuid4()), "scanId": str(uuid.uuid4()),
    "id": str(uuid.uuid4()), "ticker": "NVDA", "provider": "polygon",
    "notif_type": "signal", "slug": "alpha_vantage",
}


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
            return res.status
    except urllib.error.HTTPError as e:
        return e.code
    except urllib.error.URLError:
        return 0


# Its own tenant. Fuzzing writes to tenant-wide config and a malformed-but-VALID
# body can land — that is the point of the test, and it must not be observable
# anywhere else. Previously this ran as the seeded admin of the shared default
# tenant and corrupted branding for test_admin_flow.
TENANT = provision_tenant("fuzz")


def _write_routes():
    with urllib.request.urlopen(f"{API}/openapi.json") as res:
        spec = json.loads(res.read())
    out = []
    for path, methods in spec["paths"].items():
        for method in methods:
            if method.upper() in ("POST", "PUT", "PATCH"):
                out.append((method.upper(), path))
    return out


def _concretize(path: str) -> str:
    for name, val in PARAMS.items():
        path = path.replace("{" + name + "}", val)
    return path


def test_no_write_endpoint_5xxes_on_malformed_input():
    fatal = []
    # skip endpoints whose side effects would derail the run or are auth-flows
    SKIP = {"/v1/auth/login", "/v1/auth/register", "/v1/me/delete"}
    _fuzz(TENANT.admin_token, SKIP, fatal)
    assert not fatal, f"write endpoints 5xx'd on malformed input: {fatal}"


def _fuzz(token: str, SKIP: set, fatal: list) -> None:
    for method, path in _write_routes():
        if path in SKIP:
            continue
        concrete = _concretize(path)
        if "{" in concrete:  # an unmapped path param — skip rather than 404-noise
            continue
        for body in FUZZ_BODIES:
            status = _req(method, concrete, token=token, body=body)
            if status >= 500:
                fatal.append((method, path, status, body))
                break
