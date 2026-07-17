"""FX-B integration: as-of anchoring, interval candles, scheduler, guardrail.

Needs the live compose stack: HARMONY_INTEGRATION=1 pytest ...
"""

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


def _register():
    email = f"tf-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    _, body = _req("POST", "/v1/auth/register", body={"email": email, "password": "pw123456"})
    return body["access_token"]


def _wait_completed(token, analysis_id, timeout=90) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, a = _req("GET", f"/v1/analyses/{analysis_id}", token)
        if a["status"] in ("completed", "failed"):
            assert a["status"] == "completed", a.get("error")
            return a
        time.sleep(2)
    raise AssertionError("analysis timed out")


def test_h4_analysis_anchors_to_last_closed_candle():
    from harmony_core.timeframes import last_closed_boundary

    token = _register()
    status, created = _req("POST", "/v1/analyses", token,
                           {"ticker": "EURUSD", "timeframe": "4h"})
    assert status == 202
    analysis = _wait_completed(token, created["id"])
    assert analysis["timeframe"] == "4h"
    assert analysis["source"] == "manual"
    anchor = datetime.fromisoformat(analysis["as_of_at"])
    expected = last_closed_boundary(datetime.now(timezone.utc), "4h")
    assert anchor == expected, "analysis not anchored to the last closed H4 candle"
    # anchor is never a forming bar: it must be in the past
    assert anchor <= datetime.now(timezone.utc)


def test_h4_signal_carries_timeframe_and_bar_expiry():
    """A conviction H4 FX run must yield a signal expiring ~6 bars out."""
    from harmony_engine.runner import StubRunner

    import asyncio

    from harmony_core.timeframes import bars_expiry, last_closed_boundary

    anchor = last_closed_boundary(datetime.now(timezone.utc), "4h")

    def stub_rating(ticker):
        async def go():
            events = [
                e async for e in StubRunner(speed=0).run(
                    ticker, anchor.date().isoformat(),
                    config={"asset_class": "fx", "timeframe": "4h",
                            "as_of": anchor.isoformat()},
                )
            ]
            return next(e.data for e in events if e.event == "decision.final")["rating"]
        return asyncio.run(go())

    # FX six-letter pairs: scan quote currencies until conviction (must be a
    # real ISO pair so classification stays fx)
    quotes = ["USD", "JPY", "CHF", "CAD", "AUD", "NZD", "SEK", "NOK", "DKK",
              "SGD", "HKD", "MXN", "ZAR", "TRY", "PLN"]
    bases = ["EUR", "GBP", "AUD", "NZD", "USD", "CHF", "CAD", "SEK", "NOK"]
    ticker = None
    for b in bases:
        for q in quotes:
            if b == q:
                continue
            t = f"{b}{q}"
            if stub_rating(t) >= 4:
                ticker = t
                break
        if ticker:
            break
    assert ticker, "no conviction FX pair found"

    token = _register()
    _, created = _req("POST", "/v1/analyses", token,
                      {"ticker": ticker, "timeframe": "4h"})
    _wait_completed(token, created["id"])

    _, ideas = _req("GET", f"/v1/ideas?status=active&ticker={ticker}", token)
    idea = next((i for i in ideas["items"] if i["timeframe"] == "4h"), None)
    assert idea is not None, "H4 signal missing"
    assert idea["asset_class"] == "fx"
    # validate against the idea's OWN anchor: the active list can serve an
    # older H4 signal for the same pair from an earlier boundary (shared dev
    # tenant), and a Friday anchor legitimately shifts expiry across the
    # weekend gap — the invariant is expiry == 6 weekend-aware bars from
    # the signal's as_of, not from this test run's clock
    own_anchor = datetime.fromisoformat(idea["as_of_at"])
    expected_expiry = bars_expiry(own_anchor, "4h", "fx")
    got_expiry = datetime.fromisoformat(idea["expires_at"])
    assert abs((got_expiry - expected_expiry).total_seconds()) < 3600 * 5, (
        f"expiry {got_expiry} not ~6 H4 bars from its anchor {own_anchor}"
    )


def test_intraday_candles_endpoint():
    token = _register()
    status, body = _req("GET", "/v1/tickers/EURUSD/candles?interval=4h", token)
    assert status == 200
    candles = body["candles"]
    assert len(candles) > 200
    assert ":" in candles[-1]["time"], "intraday stamps must carry time of day"
    status, _ = _req("GET", "/v1/tickers/EURUSD/candles?interval=5m", token)
    assert status == 422


def test_cadence_guardrail_and_scheduler():
    token = _register()
    _req("PUT", "/v1/watchlist/EURUSD", token)

    # enabling intraday auto without confirmation → 422 with the estimate
    status, body = _req("PATCH", "/v1/watchlist/EURUSD/config", token,
                        {"timeframe": "15m", "auto_analyze": True})
    assert status == 422
    assert body["detail"]["runs_per_day"] == 96
    assert body["detail"]["est_cost_per_day_usd"] > 0

    # confirmed H4 enable succeeds
    status, body = _req("PATCH", "/v1/watchlist/EURUSD/config", token,
                        {"timeframe": "4h", "auto_analyze": True, "confirm_cost": True})
    assert status == 200 and body["auto_analyze"] is True

    # trigger the scheduler twice; idempotency = at most one auto row per anchor
    for _ in range(2):
        subprocess.run(
            ["docker", "compose", "exec", "-T", "worker", "python", "-c", """
import asyncio, os
from arq import create_pool
from arq.connections import RedisSettings
async def go():
    pool = await create_pool(RedisSettings.from_dsn(os.environ['REDIS_URL']))
    await pool.enqueue_job('run_scheduled_analyses')
    await pool.aclose()
asyncio.run(go())"""],
            capture_output=True, check=True,
        )
        time.sleep(6)

    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "harmony",
         "-d", "harmony", "-t", "-A", "-c",
         "SELECT count(*) FROM analyses WHERE ticker='EURUSD' AND source='auto' "
         "AND timeframe='4h' AND as_of_at = "
         "(SELECT max(as_of_at) FROM analyses WHERE ticker='EURUSD' AND source='auto')"],
        capture_output=True, text=True, check=True,
    )
    fired = out.stdout.strip()
    # scheduler only fires within 16 min of an H4 close; both outcomes valid,
    # but never more than one row per anchor
    assert fired in ("", "0", "1"), f"duplicate auto analyses per anchor: {fired}"

    # cleanup: disable auto so the live cron doesn't keep analyzing EURUSD
    _req("PATCH", "/v1/watchlist/EURUSD/config", token,
         {"timeframe": "4h", "auto_analyze": False})
