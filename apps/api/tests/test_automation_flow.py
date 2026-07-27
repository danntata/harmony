"""VT-C integration: track-record-gated scheduled paper execution.

DoD pair: (1) a cohort below threshold cannot be enabled — server-side, not
just hidden in the UI; (2) an eligible cohort auto-places exactly one paper
order per signal (idempotent under job redelivery), and disabling stops
placement immediately.
"""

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

TENANT = provision_tenant("auto")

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


def _sql(query: str) -> str:
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "harmony",
         "-d", "harmony", "-t", "-A", "-c", query],
        capture_output=True, text=True, check=True,
    )
    # INSERT … RETURNING prints the value plus an "INSERT 0 1" tail line
    text = out.stdout.strip()
    return text.splitlines()[0] if text else ""


def _admin():
    return TENANT.admin_token


def _seed_track_record(instrument: str, timeframe: str, n: int, pnl: float):
    """Synthesize n closed paper trades so the gate has history to read.
    (The gate consumes closed paper_positions; provenance is exercised by
    the execution-flow suite.)"""
    # Seed into this suite's own tenant. These rows used to land in the shared
    # default tenant, where they showed up on everyone else's journey board and
    # dashboard and had to be purged by hand.
    admin_user = TENANT.admin.user_id
    tenant = TENANT.tenant_id
    # signals give the cohort its timeframe dimension
    aid = _sql(
        "INSERT INTO analyses (id, tenant_id, user_id, ticker, trade_date, status, timeframe) "
        f"VALUES (gen_random_uuid(), '{tenant}', '{admin_user}', '{instrument}', "
        f"current_date, 'completed', '{timeframe}') RETURNING id"
    )
    sid = _sql(
        "INSERT INTO signals (id, tenant_id, analysis_id, ticker, direction, rating, "
        "status, timeframe, created_at) "
        f"VALUES (gen_random_uuid(), '{tenant}', '{aid}', '{instrument}', 'buy', 4, "
        f"'active', '{timeframe}', now()) RETURNING id"
    )
    for i in range(n):
        _sql(
            "INSERT INTO paper_positions (id, tenant_id, user_id, signal_id, instrument, "
            "direction, units, entry_price, status, close_price, close_reason, "
            "realized_pnl, opened_at, closed_at) "
            f"VALUES (gen_random_uuid(), '{tenant}', '{admin_user}', '{sid}', "
            f"'{instrument}', 'buy', 100, 1.10, 'closed', 1.11, 'tp', {pnl}, "
            f"now() - interval '{n - i} hours', now() - interval '{n - i} hours')"
        )
    return sid, tenant, admin_user


def _new_signal(instrument: str, timeframe: str, tenant: str, user: str) -> str:
    """One executable signal (each needs its own analysis: 1:1 unique)."""
    aid = _sql(
        "INSERT INTO analyses (id, tenant_id, user_id, ticker, trade_date, status, timeframe) "
        f"VALUES (gen_random_uuid(), '{tenant}', '{user}', '{instrument}', "
        f"current_date, 'completed', '{timeframe}') RETURNING id"
    )
    return _sql(
        "INSERT INTO signals (id, tenant_id, analysis_id, ticker, direction, rating, "
        "status, timeframe, confidence, price_at_signal, entry_low, entry_high, "
        "stop_loss, take_profit, created_at) "
        f"VALUES (gen_random_uuid(), '{tenant}', '{aid}', '{instrument}', 'buy', 5, "
        f"'active', '{timeframe}', 0.9, 1.1000, 1.0990, 1.1010, 1.0940, 1.1120, now()) "
        "RETURNING id"
    )


def _enqueue_auto(sid: str, tenant: str):
    """Enqueue maybe_auto_execute exactly as the validation hook does."""
    script = (
        "import asyncio, os\n"
        "from arq import create_pool\n"
        "from arq.connections import RedisSettings\n"
        "async def go():\n"
        "    pool = await create_pool(RedisSettings.from_dsn(os.environ['REDIS_URL']))\n"
        f"    await pool.enqueue_job('maybe_auto_execute', '{sid}', '{tenant}')\n"
        "asyncio.run(go())"
    )
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "worker", "python", "-c", script],
        capture_output=True, text=True,
    )
    assert out.returncode == 0, out.stderr[:300]


def test_gate_blocks_thin_cohorts_server_side():
    token = _admin()
    # Enabling a cohort requires demo execution to be on. This used to pass
    # only because another suite had already enabled it in the shared tenant —
    # the test was reading someone else's setup. Do it explicitly.
    code, _ = _req("PUT", "/v1/admin/execution-config", token,
                   {"broker": "stub", "enabled": True, "mandate": {}})
    assert code == 200
    thin = f"GA{uuid.uuid4().hex[:4].upper()}"  # zero history
    code, body = _req("PUT", "/v1/automation/cohorts", token, {
        "instrument": thin, "timeframe": "1d", "enabled": True,
    })
    assert code == 422 and "track-record gate" in body["detail"]
    # disabled rows for bookkeeping are fine
    code, _ = _req("PUT", "/v1/automation/cohorts", token, {
        "instrument": thin, "timeframe": "1d", "enabled": False,
    })
    assert code == 200


def test_eligible_cohort_auto_places_once_and_halts():
    token = _admin()
    instrument = f"GB{uuid.uuid4().hex[:4].upper()}"
    seeded_sid, tenant, admin_user = _seed_track_record(instrument, "1d", n=31, pnl=25.0)

    # broker + mandate on, whitelist the cohort instrument
    code, _ = _req("PUT", "/v1/admin/execution-config", token, {
        "broker": "stub", "enabled": True,
        "mandate": {"allowed_instruments": [instrument],
                    "max_units_per_order": 1000000,
                    "max_total_exposure_usd": 100000000,
                    "max_trades_per_day": 1000000},
    })
    assert code == 200
    _req("POST", "/v1/execution/resume", token)

    code, body = _req("PUT", "/v1/automation/cohorts", token, {
        "instrument": instrument, "timeframe": "1d", "enabled": True,
        "max_auto_per_day": 3, "risk_pct": 0.5,
    })
    assert code == 200, body

    # eligibility is visible on the dashboard feed
    _, cohorts = _req("GET", "/v1/automation/cohorts", token)
    mine = next(c for c in cohorts["items"] if c["instrument"] == instrument)
    assert mine["eligible"] and mine["track_record"]["trades"] == 31

    # a fresh executable signal in the cohort (stop/levels + confidence set)
    sid = _new_signal(instrument, "1d", tenant, admin_user)
    # validation terminal → automation trigger (simulate the worker hook by
    # enqueueing the job directly, twice, to prove idempotency under redelivery)
    for _ in range(2):
        _enqueue_auto(sid, tenant)
        time.sleep(2)

    deadline = time.time() + 60
    count = "0"
    while time.time() < deadline:
        count = _sql(f"SELECT count(*) FROM paper_orders WHERE signal_id = '{sid}'")
        if count == "1":
            time.sleep(6)  # let the second delivery race, then recount
            count = _sql(f"SELECT count(*) FROM paper_orders WHERE signal_id = '{sid}'")
            break
        time.sleep(3)
    assert count == "1", f"expected exactly one auto order, got {count}"
    assert _sql(
        f"SELECT idempotency_key FROM paper_orders WHERE signal_id = '{sid}'"
    ) == f"auto-{sid}"

    # audit trail joins order → signal → analysis, tagged auto
    _, audit = _req("GET", "/v1/automation/audit", token)
    entry = next(a for a in audit["items"] if a["signal_id"] == sid)
    assert entry["auto"] is True and entry["analysis_id"]

    # one-tap halt stops placement immediately: new signal, no order
    _req("POST", f"/v1/automation/cohorts/{mine['id']}/halt", token)
    sid2 = _new_signal(instrument, "1d", tenant, admin_user)
    _enqueue_auto(sid2, tenant)
    time.sleep(10)
    assert _sql(f"SELECT count(*) FROM paper_orders WHERE signal_id = '{sid2}'") == "0"
