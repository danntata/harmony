"""Phase 6 integration: holdings CRUD, CSV import, valuation, dashboard.

Needs the live compose stack: HARMONY_INTEGRATION=1 pytest ...
"""

import json
import os
import urllib.request
import uuid

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — set HARMONY_INTEGRATION=1", allow_module_level=True)

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")


def _req(method: str, path: str, token: str | None = None, body: dict | None = None):
    req = urllib.request.Request(
        f"{API}{path}",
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
def token() -> str:
    email = f"pf-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    status, body = _req("POST", "/v1/auth/register", body={"email": email, "password": "pw123456"})
    assert status == 201
    return body["access_token"]


def test_holdings_crud_and_valuation(token):
    status, _ = _req("POST", "/v1/portfolios/holdings", token,
                     {"ticker": "nvda", "quantity": 10, "cost_basis": 100, "sector": "Tech"})
    assert status == 201
    # duplicate rejected
    status, _ = _req("POST", "/v1/portfolios/holdings", token,
                     {"ticker": "NVDA", "quantity": 5})
    assert status == 409

    status, body = _req("GET", "/v1/portfolios", token)
    assert status == 200
    positions = body["valuation"]["positions"]
    assert len(positions) == 1
    pos = positions[0]
    assert pos["ticker"] == "NVDA"
    assert pos["value"] > 0  # priced from candles (stub or AV)
    assert pos["weight_pct"] == 100.0
    assert body["risk"]["top_position"]["ticker"] == "NVDA"
    assert body["risk"]["concentration_warning"] is True  # single position = 100%
    assert "collecting data" in body["risk"]["sharpe_status"]

    status, _ = _req("DELETE", f"/v1/portfolios/holdings/{pos['id']}", token)
    assert status == 204


def test_csv_import_dry_run_then_commit(token):
    rows = [
        {"ticker": "MSFT", "quantity": 5, "cost_basis": 300, "sector": "Tech"},
        {"ticker": "JPM", "quantity": 8, "sector": "Financials"},
        {"ticker": "MSFT", "quantity": 2},  # duplicate in file
        {"ticker": "BAD!!", "quantity": 1},  # invalid chars
    ]
    status, body = _req("POST", "/v1/portfolios/import", token,
                        {"rows": rows, "dry_run": True})
    assert status == 200
    assert body["valid"] == 2
    assert body["invalid"] == 2

    good = [r for r in rows[:2]]
    status, body = _req("POST", "/v1/portfolios/import", token,
                        {"rows": good, "dry_run": False, "replace": True})
    assert status == 200
    assert body["imported"] == 2

    _, body = _req("GET", "/v1/portfolios", token)
    tickers = {p["ticker"] for p in body["valuation"]["positions"]}
    assert tickers == {"MSFT", "JPM"}
    sectors = {s["sector"] for s in body["risk"]["sector_exposure"]}
    assert sectors == {"Tech", "Financials"}


def test_snapshot_and_dashboard(token):
    status, _ = _req("POST", "/v1/portfolios/snapshot", token)
    assert status == 204

    status, body = _req("GET", "/v1/dashboard", token)
    assert status == 200
    p = body["portfolio"]
    assert p is not None
    assert p["total_value"] > 0
    assert len(p["spark"]) >= 1
    assert p["allocation"], "allocation slices missing"
    assert body["active_analyses"] == []


def test_dashboard_requires_auth():
    status, _ = _req("GET", "/v1/dashboard")
    assert status == 401
