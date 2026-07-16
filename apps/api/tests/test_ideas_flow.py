"""Phase 8 integration: signal derivation, /ideas, lifecycle + alerts.

Needs the live compose stack: HARMONY_INTEGRATION=1 pytest ...
Conviction tickers are computed locally via the deterministic StubRunner so
the test never guesses at verdicts.
"""

import asyncio
import json
import os
import subprocess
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


def _stub_decision(ticker: str) -> dict:
    """Run the deterministic stub locally to predict the verdict."""
    from datetime import datetime, timezone

    from harmony_engine.runner import StubRunner

    async def go():
        events = [e async for e in StubRunner(speed=0).run(ticker, datetime.now(timezone.utc).date().isoformat())]
        return next(e.data for e in events if e.event == "decision.final")

    return asyncio.run(go())


def _conviction_ticker(prefix: str) -> str:
    prefix = f"{prefix}{uuid.uuid4().hex[:3].upper()}"  # unique per run — reruns must not collide with old signals
    for i in range(60):
        t = f"{prefix}{i:02d}"
        if _stub_decision(t).get("rating", 3) >= 4:
            return t
    raise AssertionError("no conviction ticker found (statistically impossible)")


def _register():
    email = f"idea-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    _, body = _req("POST", "/v1/auth/register", body={"email": email, "password": "pw123456"})
    return body["access_token"]


def _admin():
    _, body = _req("POST", "/v1/auth/login",
                   body={"email": "admin@harmonycapital.dev", "password": "harmony-admin-1"})
    return body["access_token"]


def _run(token, ticker):
    _, created = _req("POST", "/v1/analyses", token, {"ticker": ticker})
    deadline = time.time() + 90
    while time.time() < deadline:
        _, a = _req("GET", f"/v1/analyses/{created['id']}", token)
        if a["status"] in ("completed", "failed"):
            assert a["status"] == "completed"
            return
        time.sleep(2)
    raise AssertionError("analysis timed out")


def _current_price(token, ticker) -> float:
    _, body = _req("GET", f"/v1/tickers/{ticker}/candles", token)
    return float(body["candles"][-1]["close"])


def _sql(query: str) -> str:
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "harmony",
         "-d", "harmony", "-t", "-A", "-c", query],
        capture_output=True, text=True, check=True,
    )
    return out.stdout.strip()


def _evaluate_and_wait(admin_token, ticker, want_status, timeout=150):
    _req("POST", "/v1/admin/signals/evaluate", admin_token)
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = _sql(f"SELECT status FROM signals WHERE ticker = '{ticker}'")
        if status == want_status:
            return
        time.sleep(2)
    raise AssertionError(f"signal for {ticker} never became {want_status}")


def test_conviction_verdict_creates_active_idea():
    token = _register()
    ticker = _conviction_ticker("CV")
    _run(token, ticker)
    # status=all: the 10-min evaluation cron may legitimately close a fresh
    # stub signal (candle walk ≠ proposal levels) — this test asserts creation
    _, body = _req("GET", f"/v1/ideas?status=all&ticker={ticker}", token)
    idea = next((i for i in body["items"] if i["ticker"] == ticker), None)
    assert idea is not None
    assert idea["direction"] == "buy" and idea["rating"] >= 4
    for field in ("entry_low", "entry_high", "stop_loss", "take_profit",
                  "price_at_signal", "expires_at"):
        assert idea[field], f"{field} missing"
    assert idea["stop_loss"] < idea["entry_low"] <= idea["entry_high"] < idea["take_profit"]
    assert idea["reasoning"] and idea["analysis_id"]


def test_lifecycle_target_hit_records_win_and_notifies_watcher():
    admin, watcher = _admin(), _register()
    ticker = _conviction_ticker("LT")
    _req("PUT", f"/v1/watchlist/{ticker}", watcher)
    _run(_register(), ticker)

    price = _current_price(watcher, ticker)
    # Force the target below the current price so evaluation closes it as a win
    _sql(f"UPDATE signals SET take_profit = {price * 0.9:.4f}, "
         f"stop_loss = {price * 0.4:.4f}, price_at_signal = {price * 0.85:.4f} "
         f"WHERE ticker = '{ticker}'")
    _evaluate_and_wait(admin, ticker, "triggered")

    _, closed = _req("GET", "/v1/ideas?status=closed", watcher)
    idea = next(i for i in closed["items"] if i["ticker"] == ticker)
    assert idea["outcome"] == "win"
    assert idea["realized_move_pct"] and idea["realized_move_pct"] > 0
    assert idea["close_price"]

    deadline = time.time() + 90
    got = False
    while time.time() < deadline and not got:
        _, feed = _req("GET", "/v1/notifications", watcher)
        got = any("triggered" in i["title"] and ticker in i["title"] for i in feed["items"])
        time.sleep(1)
    assert got, "watcher never notified of the idea outcome"


def test_entry_zone_alert_fires_once():
    admin, watcher = _admin(), _register()
    ticker = _conviction_ticker("EZ")
    _req("PUT", f"/v1/watchlist/{ticker}", watcher)
    _run(_register(), ticker)

    price = _current_price(watcher, ticker)
    # Bracket the current price; keep stop/target far away so it stays active
    _sql(f"UPDATE signals SET entry_low = {price * 0.95:.4f}, "
         f"entry_high = {price * 1.05:.4f}, stop_loss = {price * 0.4:.4f}, "
         f"take_profit = {price * 3:.4f} WHERE ticker = '{ticker}'")

    _req("POST", "/v1/admin/signals/evaluate", admin)
    deadline = time.time() + 150
    count = 0
    while time.time() < deadline and count == 0:
        _, feed = _req("GET", "/v1/notifications", watcher)
        count = sum(
            1 for i in feed["items"]
            if i["notif_type"] == "price_alert" and "entry zone" in i["title"] and ticker in i["title"]
        )
        time.sleep(2)
    assert count == 1

    # Second evaluation must not duplicate the one-shot alert
    _req("POST", "/v1/admin/signals/evaluate", admin)
    time.sleep(8)
    _, feed = _req("GET", "/v1/notifications", watcher)
    count = sum(
        1 for i in feed["items"]
        if i["notif_type"] == "price_alert" and "entry zone" in i["title"] and ticker in i["title"]
    )
    assert count == 1
    assert _sql(f"SELECT status FROM signals WHERE ticker = '{ticker}'") == "active"
