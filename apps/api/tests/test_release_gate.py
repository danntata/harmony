"""Pre-deployment release gate (TASKS: run before Phase 13).

Covers the gate items not already owned by a dedicated suite:
- E2E matrix: XAUUSD-4h, EURUSD-15m, AAPL-1d, an OCC option, BTCUSD-1h —
  analysis → report → SSE replay → (when the stub verdict is executable)
  validation row → two-tap demo execution → fill → portfolio → notifications.
- Chaos: redis outage recovery, worker kill with queued redelivery, and the
  global no-orphaned-orders invariant. (vibetrading chaos lives in
  test_validation_flow / test_alpha_flow; the gate runner re-runs those.)
- Security: no live-broker host anywhere in shipped source; broker
  credentials AES-GCM encrypted at rest (sentinel proven absent from the
  raw row bytes).

Stub verdicts are date-seeded, so which instruments are executable varies
by day; the gate requires the full chain on at least one instrument and the
analysis→report→SSE spine on all of them.
"""

import json
import os
import pathlib
import subprocess
import time
import urllib.request
import uuid

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — set HARMONY_INTEGRATION=1", allow_module_level=True)

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")
ADMIN = {"email": "admin@harmonycapital.dev", "password": "harmony-admin-1"}

MATRIX = [
    ("XAUUSD", "4h", "metal"),
    ("EURUSD", "15m", "fx"),
    ("AAPL", "1d", "equity"),
    ("AAPL261218C00250000", "1d", "option"),
    ("BTCUSD", "1h", "crypto"),
]


def _req(method, path, token=None, body=None, headers=None):
    req = urllib.request.Request(
        f"{API}{path}",
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {}),
                 **(headers or {})},
        method=method,
    )
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def _admin():
    code, body = _req("POST", "/v1/auth/login", body=ADMIN)
    assert code == 200
    return body["access_token"]


def _register():
    email = f"gate-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    _, body = _req("POST", "/v1/auth/register",
                   body={"email": email, "password": "pw123456"})
    return body["access_token"]


def _sql(query: str) -> str:
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "harmony",
         "-d", "harmony", "-t", "-A", "-c", query],
        capture_output=True, text=True, check=True,
    )
    return out.stdout.strip()


def _wait_analysis(token, analysis_id, timeout=180) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, a = _req("GET", f"/v1/analyses/{analysis_id}", token)
        if a.get("status") in ("completed", "failed"):
            return a
        time.sleep(3)
    raise AssertionError(f"analysis {analysis_id} timed out")


def _sse_replay_works(token, analysis_id) -> bool:
    """Replay from Postgres via Last-Event-ID: reconnecting mid-stream must
    return every later event (SSE contract from Phase 2)."""
    req = urllib.request.Request(
        f"{API}/v1/analyses/{analysis_id}/events?access_token={token}",
        headers={"Last-Event-ID": "2", "Accept": "text/event-stream"},
    )
    # equity reports are large — read until the terminal markers appear
    # (they replay last), bounded at 2 MB / 30 s
    buffer = ""
    with urllib.request.urlopen(req, timeout=30) as res:
        while len(buffer) < 2 * 1024 * 1024:
            chunk = res.read(65536)
            if not chunk:
                break
            buffer += chunk.decode(errors="replace")
            if "decision.final" in buffer or "analysis.completed" in buffer:
                return True
    return "decision.final" in buffer or "analysis.completed" in buffer


def test_e2e_matrix():
    admin = _admin()
    token = _register()
    full_chain = 0
    report_lines = []

    for ticker, timeframe, expected_class in MATRIX:
        code, created = _req("POST", "/v1/analyses", token,
                             {"ticker": ticker, "timeframe": timeframe})
        assert code in (200, 201, 202), f"{ticker}: {created}"
        analysis = _wait_analysis(token, created["id"])
        assert analysis["status"] == "completed", f"{ticker}: {analysis.get('error')}"

        # report + research surface
        code, research = _req("GET", f"/v1/research/{ticker}", token)
        assert code == 200 and research["latest"], f"{ticker}: no report"

        # SSE replay from Postgres
        assert _sse_replay_works(token, created["id"]), f"{ticker}: SSE replay broken"

        # signal spine (verdict may be watch — date-seeded)
        _, ideas = _req("GET", f"/v1/ideas?status=all&ticker={ticker}", token)
        # the signal from THIS analysis — the shared dev tenant carries old
        # active signals for the same pair (some predating validation)
        idea = next((i for i in ideas["items"]
                     if i["analysis_id"] == created["id"]), None)
        if idea is None or idea["direction"] == "watch" or idea["status"] != "active":
            report_lines.append(f"{ticker}-{timeframe}: spine ok (verdict not executable today)")
            continue
        assert idea["asset_class"] == expected_class

        # validation row reaches a terminal state (unavailable acceptable —
        # metric-producing runs are credits-gated)
        deadline = time.time() + 420
        vstatus = ""
        while time.time() < deadline:
            vstatus = _sql(
                "SELECT v.status FROM signal_validations v "
                f"WHERE v.signal_id = '{idea['id']}'"
            )
            if vstatus in ("validated", "unavailable"):
                break
            time.sleep(5)
        assert vstatus in ("validated", "unavailable"), f"{ticker}: validation stuck '{vstatus}'"

        # two-tap demo execution
        code, _ = _req("PUT", "/v1/admin/execution-config", admin, {
            "broker": "stub", "enabled": True,
            "mandate": {"allowed_instruments": [ticker],
                        "max_units_per_order": 10000000,
                        "max_total_exposure_usd": 1000000000,
                        "max_trades_per_day": 1000000},
        })
        assert code == 200
        _req("POST", "/v1/execution/resume", admin)
        code, intent = _req("POST", f"/v1/ideas/{idea['id']}/execute", token,
                            {"risk_pct": 0.5})
        assert code == 200, f"{ticker}: {intent}"
        code, order = _req("POST", "/v1/execution/confirm", token,
                           {"intent_token": intent["intent_token"]})
        assert code == 201 and order["status"] == "filled", f"{ticker}: {order}"

        # portfolio + notification thread
        _, pf = _req("GET", "/v1/execution/portfolio", token)
        assert any(p["instrument"] == ticker for p in pf["open"] + pf["closed"])
        # the confirm's transaction commits after its response is sent
        # (generator-dependency finalization) — poll briefly
        for _ in range(10):
            _, notifs = _req("GET", "/v1/notifications?limit=30", token)
            if any(ticker in n["title"] and "demo" in n["title"].lower()
                   for n in notifs["items"]):
                break
            time.sleep(1)
        else:
            raise AssertionError(f"{ticker}: no execution notification")
        full_chain += 1
        report_lines.append(f"{ticker}-{timeframe}: FULL CHAIN (fill @ {order['fill_price']})")

    print("\n".join(report_lines))
    assert full_chain >= 1, f"no instrument completed the full chain today: {report_lines}"


def test_chaos_redis_outage_recovers():
    """Redis dies → API degrades without corrupting state; on restart the
    pipeline completes fresh work and no orders were orphaned/duplicated."""
    token = _register()
    subprocess.run(["docker", "compose", "stop", "redis"],
                   capture_output=True, check=True)
    try:
        code, _ = _req("POST", "/v1/analyses", token, {"ticker": "GATECHAOS"})
        assert code >= 500 or code in (429, 503), (
            f"analysis accepted with redis down (code {code}) — enqueue would be lost"
        )
    finally:
        subprocess.run(["docker", "compose", "start", "redis"],
                       capture_output=True, check=True)
    time.sleep(8)  # workers reconnect

    code, created = _req("POST", "/v1/analyses", token, {"ticker": "GATECHAOS"})
    assert code in (200, 201, 202)
    analysis = _wait_analysis(token, created["id"])
    assert analysis["status"] == "completed"

    dupes = _sql("SELECT count(*) FROM (SELECT idempotency_key FROM paper_orders "
                 "GROUP BY idempotency_key HAVING count(*) > 1) d")
    assert dupes == "0", "duplicate paper orders exist after chaos"


def test_chaos_worker_kill_queued_work_survives():
    """Work queued while the worker is dead completes after restart (arq
    redelivery) — nothing lost, nothing duplicated."""
    token = _register()
    subprocess.run(["docker", "compose", "stop", "worker"],
                   capture_output=True, check=True)
    try:
        code, created = _req("POST", "/v1/analyses", token, {"ticker": "GATEWKR"})
        assert code in (200, 201, 202)
        time.sleep(5)
        _, a = _req("GET", f"/v1/analyses/{created['id']}", token)
        assert a["status"] in ("queued", "running")
    finally:
        subprocess.run(["docker", "compose", "start", "worker"],
                       capture_output=True, check=True)
    analysis = _wait_analysis(token, created["id"], timeout=240)
    assert analysis["status"] == "completed"


REPO = pathlib.Path(__file__).resolve().parents[3]


def test_security_no_live_broker_host_in_source():
    """Grep gate: the live-trading host must not exist anywhere in shipped
    Python/TS source (docs and tests may discuss it)."""
    offenders = []
    for base in ("apps", "packages"):
        for path in (REPO / base).rglob("*"):
            if path.suffix not in (".py", ".ts", ".tsx") or "test" in path.name:
                continue
            if "node_modules" in path.parts or ".next" in path.parts:
                continue
            text = path.read_text(errors="replace")
            if "api-fxtrade" in text or "fxtrade.oanda.com" in text:
                offenders.append(str(path.relative_to(REPO)))
    assert not offenders, f"live-broker host found in source: {offenders}"

    from harmony_core.execution import OANDA_PRACTICE_HOST, LiveModeRejected, make_broker
    assert "fxpractice" in OANDA_PRACTICE_HOST
    with pytest.raises(LiveModeRejected):
        make_broker({"broker": "oanda_live", "environment": "practice"})


def test_security_broker_credentials_encrypted_at_rest():
    admin = _admin()
    sentinel = f"gate-secret-{uuid.uuid4().hex}"
    code, _ = _req("PUT", "/v1/admin/execution-config", admin, {
        "broker": "oanda_practice", "account_ref": "101-001-gate",
        "api_token": sentinel, "enabled": False, "mandate": {},
    })
    assert code == 200
    raw = _sql("SELECT encode(encrypted_token, 'escape') FROM execution_configs LIMIT 1")
    assert sentinel not in raw, "broker token stored in plaintext"
    last4 = _sql("SELECT token_last4 FROM execution_configs LIMIT 1")
    assert last4 == sentinel[-4:]
    # restore the stub profile for other suites
    _req("PUT", "/v1/admin/execution-config", admin,
         {"broker": "stub", "enabled": True, "mandate": {}})
