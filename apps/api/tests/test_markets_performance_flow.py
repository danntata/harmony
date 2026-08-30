"""Phase 10 integration: markets hub, performance analytics, daily digest.

Needs the live compose stack: HARMONY_INTEGRATION=1 pytest ...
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

from _tenants import provision_tenant  # noqa: E402  (after the skip guard)

TENANT = provision_tenant("mkt")

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")
MAILHOG = os.environ.get("HARMONY_MAILHOG_URL", "http://localhost:8025")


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


def _register():
    m = TENANT.member()
    return m.email, m.token


def _admin():
    return TENANT.admin_token


def _sql(query: str) -> str:
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "harmony",
         "-d", "harmony", "-t", "-A", "-c", query],
        capture_output=True, text=True, check=True,
    )
    return out.stdout.strip()


def test_markets_hub_structure():
    _, token = _register()
    status, body = _req("GET", "/v1/markets", token)
    assert status == 200
    assert len(body["indices"]) == 4
    assert all(i["price"] for i in body["indices"])  # stub fallback guarantees prices
    assert len(body["sectors"]) == 11
    fg = body["fear_greed"]
    assert 0 <= fg["score"] <= 100
    assert set(fg["components"]) == {"breadth", "momentum", "calm"}
    assert "methodology" in fg
    assert "watchlist" in body["earnings"] and "upcoming" in body["earnings"]
    assert isinstance(body["trending"], list)


def test_performance_reflects_closed_signal_with_alpha():
    from datetime import datetime, timezone

    from harmony_engine.runner import StubRunner

    def stub_rating(ticker):
        async def go():
            events = [e async for e in StubRunner(speed=0).run(ticker, datetime.now(timezone.utc).date().isoformat())]
            return next(e.data for e in events if e.event == "decision.final")["rating"]
        return asyncio.run(go())

    prefix = f"PF{uuid.uuid4().hex[:3].upper()}"  # unique per run
    ticker = next(f"{prefix}{i:02d}" for i in range(60) if stub_rating(f"{prefix}{i:02d}") >= 4)

    admin = _admin()
    _, token = _register()
    _, created = _req("POST", "/v1/analyses", token, {"ticker": ticker})
    # Both waits below assert that they actually finished. They used to fall
    # through on timeout, so a worker saturated by the full suite surfaced as
    # a StopIteration on `recent_closed` 25 lines later — which reads like a
    # performance-analytics bug rather than "the run never completed".
    a = {"status": "never polled"}
    deadline = time.time() + 90
    while time.time() < deadline:
        _, a = _req("GET", f"/v1/analyses/{created['id']}", token)
        if a["status"] == "completed":
            break
        time.sleep(2)
    else:
        pytest.fail(f"analysis {created['id']} ({ticker}) did not complete "
                    f"within 90s — last status {a['status']!r}")

    _, candles = _req("GET", f"/v1/tickers/{ticker}/candles", token)
    price = float(candles["candles"][-1]["close"])
    _sql(f"UPDATE signals SET take_profit = {price * 0.9:.4f}, stop_loss = {price * 0.4:.4f}, "
         f"price_at_signal = {price * 0.85:.4f} WHERE ticker = '{ticker}'")
    _req("POST", "/v1/admin/signals/evaluate", admin)
    deadline = time.time() + 150
    while time.time() < deadline:
        if _sql(f"SELECT status FROM signals WHERE ticker = '{ticker}'") == "triggered":
            break
        time.sleep(2)
    else:
        pytest.fail(f"signal for {ticker} never reached 'triggered' within 150s "
                    f"— last status "
                    f"{_sql(f'SELECT status FROM signals WHERE ticker = {ticker!r}')!r}")

    status, perf = _req("GET", "/v1/performance", token)
    assert status == 200
    assert perf["closed_total"] >= 1
    assert perf["win_rate"] is not None
    row = next(s for s in perf["recent_closed"] if s["ticker"] == ticker)
    assert row["outcome"] == "win"
    assert row["alpha_vs_spy"] is not None  # computed at close (same-day SPY = flat)
    assert any(t["rating"] >= 4 for t in perf["by_rating"])


def test_digest_is_opt_in_and_delivers():
    email, token = _register()
    admin = _admin()

    # not opted in yet → trigger → no digest
    _req("POST", "/v1/admin/digest/send", admin)
    time.sleep(8)
    _, mail = _req("GET", f"/api/v2/search?kind=to&query={email}", base=MAILHOG)
    assert not any(
        "brief" in m["Content"]["Headers"]["Subject"][0].lower()
        for m in mail.get("items", [])
    )

    # opt in → trigger → digest arrives (email + in-app)
    status, _ = _req("PUT", "/v1/notification-preferences", token,
                     {"notif_type": "digest", "channel": "email", "enabled": True})
    assert status == 204
    _req("POST", "/v1/admin/digest/send", admin)
    deadline = time.time() + 30
    got_mail = False
    while time.time() < deadline and not got_mail:
        _, mail = _req("GET", f"/api/v2/search?kind=to&query={email}", base=MAILHOG)
        got_mail = any(
            "brief" in m["Content"]["Headers"]["Subject"][0].lower()
            for m in mail.get("items", [])
        )
        time.sleep(2)
    assert got_mail, "digest email never arrived after opt-in"
    _, feed = _req("GET", "/v1/notifications", token)
    assert any(i["notif_type"] == "digest" for i in feed["items"])
