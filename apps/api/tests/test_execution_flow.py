"""VT-B integration: two-tap demo execution against the live compose stack.

Proves the DoD trio: (1) no API path creates an order without the explicit
confirm step, (2) the kill switch blocks instantly, (3) live-mode configs are
rejected at the API. Stub broker → fully keyless.
"""

import asyncio
import json
import os
import subprocess
import time
import urllib.request
import uuid
from datetime import datetime, timezone

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — set HARMONY_INTEGRATION=1", allow_module_level=True)

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")
ADMIN = {"email": "admin@harmonycapital.dev", "password": "harmony-admin-1"}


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


def _register() -> str:
    email = f"ex-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    _, body = _req("POST", "/v1/auth/register",
                   body={"email": email, "password": "pw123456"})
    return body["access_token"]


def _admin_token() -> str:
    code, body = _req("POST", "/v1/auth/login", body=ADMIN)
    assert code == 200, f"seeded admin login failed: {body}"
    return body["access_token"]


def _sql(query: str) -> str:
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "harmony",
         "-d", "harmony", "-t", "-A", "-c", query],
        capture_output=True, text=True, check=True,
    )
    return out.stdout.strip()


def _conviction_ticker() -> str:
    from harmony_engine.runner import StubRunner

    anchor_date = datetime.now(timezone.utc).date().isoformat()
    prefix = f"EX{uuid.uuid4().hex[:3].upper()}"

    def rating(t):
        async def go():
            events = [e async for e in StubRunner(speed=0).run(t, anchor_date)]
            return next(e.data for e in events if e.event == "decision.final")["rating"]
        return asyncio.run(go())

    return next(f"{prefix}{i:02d}" for i in range(60) if rating(f"{prefix}{i:02d}") != 3)


def _make_signal(token) -> tuple[str, str]:
    ticker = _conviction_ticker()
    _, created = _req("POST", "/v1/analyses", token, {"ticker": ticker})
    deadline = time.time() + 90
    while time.time() < deadline:
        _, a = _req("GET", f"/v1/analyses/{created['id']}", token)
        if a["status"] in ("completed", "failed"):
            assert a["status"] == "completed"
            break
        time.sleep(2)
    _, ideas = _req("GET", f"/v1/ideas?status=all&ticker={ticker}", token)
    assert ideas["items"], "no signal created"
    return ideas["items"][0]["id"], ticker


# default cap is effectively unlimited: the day counter is tenant-wide and
# accumulates across suite runs; the cap test sets its own tight limit
def _configure(token, ticker, *, max_trades=1000000):
    code, body = _req("PUT", "/v1/admin/execution-config", token, {
        "broker": "stub", "enabled": True,
        "mandate": {
            "allowed_instruments": [ticker],
            "max_units_per_order": 1000000,
            "max_total_exposure_usd": 100000000,
            "max_trades_per_day": max_trades,
        },
    })
    assert code == 200, body
    # a previous test may have left the kill switch engaged
    _req("POST", "/v1/execution/resume", token)


def test_live_mode_config_rejected_at_api():
    token = _admin_token()
    for bad in ("oanda_live", "oanda", "ibkr", "alpaca_live"):
        code, _ = _req("PUT", "/v1/admin/execution-config", token,
                       {"broker": bad, "enabled": True, "mandate": {}})
        assert code == 422, f"broker '{bad}' must be rejected"


def test_two_tap_flow_and_idempotency():
    token = _register()
    signal_id, ticker = _make_signal(token)
    _configure(_admin_token(), ticker)

    # tap 1: intent — must NOT create an order
    code, intent = _req("POST", f"/v1/ideas/{signal_id}/execute", token,
                        {"risk_pct": 1.0})
    assert code == 200, intent
    conf = intent["confirmation"]
    assert conf["units"] > 0 and conf["stop_loss"] is not None
    assert _sql(f"SELECT count(*) FROM paper_orders WHERE instrument='{ticker}'") == "0"

    # tap 2: confirm — the only order-creating path
    code, order = _req("POST", "/v1/execution/confirm", token,
                       {"intent_token": intent["intent_token"]})
    assert code == 201, order
    assert order["status"] == "filled" and order["fill_price"] is not None
    assert _sql(f"SELECT count(*) FROM paper_orders WHERE instrument='{ticker}'") == "1"
    assert _sql(
        f"SELECT status FROM paper_positions WHERE instrument='{ticker}'"
    ) == "open"

    # replaying the same intent never places twice
    code, replay = _req("POST", "/v1/execution/confirm", token,
                        {"intent_token": intent["intent_token"]})
    assert code in (200, 201) and replay.get("replayed") is True
    assert _sql(f"SELECT count(*) FROM paper_orders WHERE instrument='{ticker}'") == "1"

    # order row links user → signal → broker txn (DoD)
    row = _sql(
        "SELECT (user_id IS NOT NULL)::int || '|' || (signal_id IS NOT NULL)::int "
        f"|| '|' || (broker_txn_id IS NOT NULL)::int FROM paper_orders "
        f"WHERE instrument='{ticker}'"
    )
    assert row == "1|1|1"

    # demo portfolio shows the position
    code, pf = _req("GET", "/v1/execution/portfolio", token)
    assert code == 200
    assert any(p["instrument"] == ticker for p in pf["open"])


def test_unknown_or_expired_intent_places_nothing():
    token = _admin_token()
    code, _ = _req("POST", "/v1/execution/confirm", token,
                   {"intent_token": "no-such-intent-token"})
    assert code == 404


def test_kill_switch_blocks_instantly():
    admin = _admin_token()
    token = _register()
    signal_id, ticker = _make_signal(token)
    _configure(admin, ticker)

    code, _ = _req("POST", "/v1/execution/halt", token)
    assert code == 202
    code, body = _req("POST", f"/v1/ideas/{signal_id}/execute", token,
                      {"risk_pct": 1.0})
    assert code == 422 and "kill switch" in body["detail"]

    # a pre-halt intent can't sneak through confirm either
    code, _ = _req("POST", "/v1/execution/resume", admin)
    assert code == 202
    code, intent = _req("POST", f"/v1/ideas/{signal_id}/execute", token,
                        {"risk_pct": 1.0})
    assert code == 200
    _req("POST", "/v1/execution/halt", token)
    code, body = _req("POST", "/v1/execution/confirm", token,
                      {"intent_token": intent["intent_token"]})
    assert code == 422 and "kill switch" in body["detail"]
    assert _sql(f"SELECT count(*) FROM paper_orders WHERE instrument='{ticker}'") == "0"
    _req("POST", "/v1/execution/resume", admin)


def _pick_fx_pair() -> str | None:
    """A real pair whose stub verdict is executable today (seeded by date)."""
    from harmony_engine.runner import StubRunner

    anchor_date = datetime.now(timezone.utc).date().isoformat()

    def rating(t):
        async def go():
            events = [e async for e in StubRunner(speed=0).run(t, anchor_date)]
            return next(e.data for e in events if e.event == "decision.final")["rating"]
        return asyncio.run(go())

    return next((p for p in ("XAUUSD", "EURUSD", "GBPUSD", "USDJPY")
                 if rating(p) != 3), None)


def test_position_lifecycle_tp_hit_closes_with_correct_pnl():
    """DoD: a demo position opens, updates, hits TP, and closes with correct
    pip and currency P&L — on a real FX/metal pair when today's stub verdict
    allows, else a stub equity ticker (mechanism is instrument-agnostic)."""
    token = _register()
    pair = _pick_fx_pair()
    if pair:
        _, created = _req("POST", "/v1/analyses", token, {"ticker": pair})
        deadline = time.time() + 90
        while time.time() < deadline:
            _, a = _req("GET", f"/v1/analyses/{created['id']}", token)
            if a["status"] in ("completed", "failed"):
                break
            time.sleep(2)
        _, ideas = _req("GET", f"/v1/ideas?status=all&ticker={pair}", token)
        active = next((i for i in ideas["items"]
                       if i["status"] == "active" and i["direction"] in ("buy", "sell")
                       and i["stop_loss"] is not None), None)
        if active:
            signal_id, ticker = active["id"], pair
        else:
            # the evaluator can legitimately close a fresh stub signal before
            # we execute — fall back to a fresh stub ticker
            signal_id, ticker = _make_signal(token)
    else:
        signal_id, ticker = _make_signal(token)
    _configure(_admin_token(), ticker)

    code, intent = _req("POST", f"/v1/ideas/{signal_id}/execute", token,
                        {"risk_pct": 0.5})
    assert code == 200, intent
    code, order = _req("POST", "/v1/execution/confirm", token,
                       {"intent_token": intent["intent_token"]})
    assert code == 201 and order["status"] == "filled"
    pos_id = _sql(
        f"SELECT id FROM paper_positions WHERE order_id = '{order['order_id']}'"
    )
    assert pos_id

    # force the TP onto the already-crossed side so the next evaluator pass
    # must close it at the level (long: tp below price; short: tp above)
    entry, units = map(float, _sql(
        f"SELECT entry_price || ' ' || units FROM paper_positions WHERE id='{pos_id}'"
    ).split())
    tp = round(entry * (0.995 if units > 0 else 1.005), 6)
    _sql(f"UPDATE paper_positions SET take_profit = {tp} WHERE id = '{pos_id}'")
    code, _ = _req("POST", "/v1/admin/paper/evaluate", _admin_token())
    assert code == 202

    deadline = time.time() + 90
    row = ""
    while time.time() < deadline:
        row = _sql(
            "SELECT status || '|' || coalesce(close_reason,'') || '|' || "
            "coalesce(close_price::text,'') || '|' || coalesce(realized_pnl::text,'') "
            f"FROM paper_positions WHERE id = '{pos_id}'"
        )
        if row.startswith("closed"):
            break
        time.sleep(3)
    status, reason, close_price, realized = row.split("|")
    assert status == "closed" and reason == "tp", row
    # currency P&L is exactly (close - entry) * units at the level
    assert abs(float(realized) - round((float(close_price) - entry) * units, 2)) < 0.011
    # owner got the execution notification with pip + currency P&L
    notif = _sql(
        "SELECT body FROM notifications WHERE notif_type='execution' "
        "AND body LIKE '%pips%' ORDER BY created_at DESC LIMIT 1"
    )
    assert "pips" in notif and "demo account" in notif


def test_mandate_daily_cap_enforced():
    admin = _admin_token()
    token = _register()
    signal_id, ticker = _make_signal(token)
    # the counter is tenant-wide per day: leave room for exactly one more
    _configure(admin, ticker)
    _, status = _req("GET", "/v1/execution/status", token)
    _configure(admin, ticker, max_trades=status["capacity"]["trades_today"] + 1)

    code, intent = _req("POST", f"/v1/ideas/{signal_id}/execute", token,
                        {"risk_pct": 0.5})
    assert code == 200
    code, _ = _req("POST", "/v1/execution/confirm", token,
                   {"intent_token": intent["intent_token"]})
    assert code == 201
    code, body = _req("POST", f"/v1/ideas/{signal_id}/execute", token,
                      {"risk_pct": 0.5})
    assert code == 422 and "cap" in body["detail"]
