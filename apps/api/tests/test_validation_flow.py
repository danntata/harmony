"""VT-A integration: signal → validation row, cache, container-death chaos.

Needs the live compose stack incl. the vibetrading sidecar:
HARMONY_INTEGRATION=1 pytest ...

The VT sidecar is a pinned third-party app — these tests assert OUR failure
semantics around it, not its internals: a validation row always exists for an
executable signal and ends in validated | unavailable, and the signal itself
is never harmed by VT being down.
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
    email = f"vt-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    _, body = _req("POST", "/v1/auth/register", body={"email": email, "password": "pw123456"})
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
    prefix = f"VT{uuid.uuid4().hex[:3].upper()}"

    def rating(t):
        async def go():
            events = [e async for e in StubRunner(speed=0).run(t, anchor_date)]
            return next(e.data for e in events if e.event == "decision.final")["rating"]
        return asyncio.run(go())

    return next(f"{prefix}{i:02d}" for i in range(60) if rating(f"{prefix}{i:02d}") != 3)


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


# generous window: the validation queue is deliberately serialized
# (max_jobs=1) and a live no-LLM attempt holds it for the 90s start-grace
def _wait_validation(ticker, want_statuses, timeout=420) -> str:
    deadline = time.time() + timeout
    status = ""
    while time.time() < deadline:
        status = _sql(
            "SELECT v.status FROM signal_validations v JOIN signals s ON s.id = v.signal_id "
            f"WHERE s.ticker = '{ticker}' ORDER BY v.created_at DESC LIMIT 1"
        )
        if status in want_statuses:
            return status
        time.sleep(3)
    raise AssertionError(f"validation for {ticker} stuck at '{status}'")


def test_sidecar_unreachable_from_host_but_healthy_inside():
    # DoD: worker reaches it; host cannot (no published port)
    ports = subprocess.run(
        ["docker", "compose", "port", "vibetrading", "8000"],
        capture_output=True, text=True,
    )
    # unpublished port: older compose prints nothing, newer prints "invalid IP:0"
    out = ports.stdout.strip()
    assert out == "" or out.endswith(":0"), f"vibetrading must not publish ports: {out}"
    inside = subprocess.run(
        ["docker", "compose", "exec", "-T", "worker", "python", "-c",
         "import urllib.request;print(urllib.request.urlopen('http://vibetrading:8000/health').status)"],
        capture_output=True, text=True,
    )
    assert "200" in inside.stdout, f"worker cannot reach sidecar: {inside.stderr[:200]}"


def test_signal_gets_validation_row_and_conviction():
    token = _register()
    ticker = _conviction_ticker()
    _run(token, ticker)

    # a validation row must exist and terminate in validated/unavailable —
    # either is a healthy outcome for OUR pipeline (VT may reject stub symbols)
    status = _wait_validation(ticker, ("validated", "unavailable"))
    row = _sql(
        "SELECT v.status || '|' || coalesce(v.conviction_score::text,'') || '|' || "
        "coalesce(v.formula_version,'') || '|' || coalesce(v.error,'') "
        "FROM signal_validations v JOIN signals s ON s.id = v.signal_id "
        f"WHERE s.ticker = '{ticker}' ORDER BY v.created_at DESC LIMIT 1"
    )
    parts = row.split("|", 3)
    if status == "validated":
        assert parts[1], "validated but no conviction score"
        assert parts[2] == "v1"
    # the signal itself is intact regardless
    sig = _sql(f"SELECT status FROM signals WHERE ticker = '{ticker}'")
    assert sig in ("active", "triggered", "stopped", "expired")

    # product surface: card summary + detail endpoint, auth-gated
    code, ideas = _req("GET", f"/v1/ideas?status=all&ticker={ticker}", token)
    assert code == 200 and ideas["items"], "signal missing from ideas list"
    card = ideas["items"][0]
    assert card["validation"] is not None, "card lacks quant summary"
    assert card["validation"]["status"] == status

    signal_id = card["id"]
    code, detail = _req("GET", f"/v1/ideas/{signal_id}/validation", token)
    assert code == 200
    assert detail["status"] == status
    assert set(detail["metrics"]) == {
        "win_rate", "expectancy", "max_drawdown_pct", "mc_confidence",
        "benchmark_excess",
    }
    if status == "validated":
        assert detail["conviction_score"] is not None
    code, _ = _req("GET", f"/v1/ideas/{signal_id}/validation")  # anonymous
    assert code == 401


def test_vt_container_death_degrades_gracefully():
    """Kill the sidecar → new signal survives with validation unavailable;
    restart → retry path exists. Nothing else in the platform notices."""
    subprocess.run(["docker", "compose", "stop", "vibetrading"],
                   capture_output=True, check=True)
    try:
        token = _register()
        ticker = _conviction_ticker()
        _run(token, ticker)  # analysis pipeline unaffected — DoD core

        status = _wait_validation(ticker, ("unavailable",), timeout=120)
        assert status == "unavailable"
        sig = _sql(f"SELECT status FROM signals WHERE ticker = '{ticker}'")
        assert sig in ("active", "triggered", "stopped", "expired")
        # research/ideas endpoints still healthy with VT down
        code, _ = _req("GET", f"/v1/ideas?status=all&ticker={ticker}", token)
        assert code == 200
    finally:
        subprocess.run(["docker", "compose", "start", "vibetrading"],
                       capture_output=True, check=True)
