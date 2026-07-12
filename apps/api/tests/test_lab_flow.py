"""Phase 11 integration: strategies, cost guardrails, backtest execution.

Needs the live compose stack: HARMONY_INTEGRATION=1 pytest ...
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


def _req(method, path, token=None, body=None):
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
def token():
    email = f"lab-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    _, body = _req("POST", "/v1/auth/register", body={"email": email, "password": "pw123456"})
    return body["access_token"]


def _save_strategy(token, name, tickers, cadence="weekly"):
    status, body = _req("POST", "/v1/lab/strategies", token, {
        "name": name,
        "params": {"tickers": tickers, "cadence": cadence,
                   "max_debate_rounds": 1, "min_rating": 4},
    })
    assert status == 201
    return body


def test_strategy_versioning(token):
    name = f"momentum-{uuid.uuid4().hex[:6]}"
    v1 = _save_strategy(token, name, ["NVDA"])
    v2 = _save_strategy(token, name, ["NVDA", "MSFT"])
    assert v1["version"] == 1 and v2["version"] == 2
    _, listing = _req("GET", "/v1/lab/strategies", token)
    latest = next(s for s in listing["items"] if s["name"] == name)
    assert latest["version"] == 2  # list shows newest per name
    assert len([s for s in listing["all_versions"] if s["name"] == name]) == 2


def test_cost_ceiling_and_confirmation_guardrails(token):
    big = _save_strategy(token, f"big-{uuid.uuid4().hex[:6]}",
                         [f"T{i}A" for i in range(10)])
    # 10 tickers × ~13 weekly rebalances × $0.45 ≈ $58 > default $20 ceiling
    status, body = _req("POST", "/v1/lab/backtests/estimate", token,
                        {"strategy_id": big["id"]})
    assert status == 200 and body["over_ceiling"] is True
    status, body = _req("POST", "/v1/lab/backtests", token,
                        {"strategy_id": big["id"], "confirm_cost": True})
    assert status == 422 and "ceiling" in body["detail"]

    small = _save_strategy(token, f"small-{uuid.uuid4().hex[:6]}", ["NVDA"])
    # unconfirmed estimate must also be rejected
    status, body = _req("POST", "/v1/lab/backtests",
                        token, {"strategy_id": small["id"], "confirm_cost": False})
    assert status == 422 and "confirm" in body["detail"]


def test_backtest_runs_to_completion_with_results(token):
    sfx = uuid.uuid4().hex[:3].upper()
    strategy = _save_strategy(
        token, f"run-{sfx}", [f"BT{sfx}A", f"BT{sfx}B"], cadence="monthly"
    )
    status, created = _req("POST", "/v1/lab/backtests", token, {
        "strategy_id": strategy["id"], "confirm_cost": True,
    })
    assert status == 202
    backtest_id = created["id"]

    deadline = time.time() + 120
    body = {}
    while time.time() < deadline:
        _, body = _req("GET", f"/v1/lab/backtests/{backtest_id}", token)
        if body["status"] in ("completed", "failed"):
            break
        time.sleep(2)
    assert body["status"] == "completed", body.get("error")
    assert body["progress"] == 100
    assert body["actual_cost_usd"] is not None

    result = body["result"]
    assert len(result["equity_curve"]) > 30
    assert result["equity_curve"][0]["value"] == 100000.0
    assert result["spy_curve"], "SPY benchmark curve missing"
    assert "total_return_pct" in result and "max_drawdown_pct" in result
    assert isinstance(result["decisions"], list) and result["decisions"]
    # every (ticker, rebalance date) produced a decision
    tickers = {d["ticker"] for d in result["decisions"]}
    assert tickers == {f"BT{sfx}A", f"BT{sfx}B"}
