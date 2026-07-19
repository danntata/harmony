"""SIH-B integration: kick off a scan → ranked results; guards + chaos.

Keyless — stub candles make the whole universe scan deterministic and instant.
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

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")

ICT_PINE = """//@version=5
indicator("ICT Key Levels", overlay=true)
pdh = request.security(syminfo.tickerid, "D", high[1])
pdl = request.security(syminfo.tickerid, "D", low[1])
weeklyOpen = request.security(syminfo.tickerid, "W", open)
// London. Enter on key level and reject. Forex, Gold (XAUUSD), Indices. RR 1:3.
"""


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


def _register() -> str:
    email = f"scan-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    _, body = _req("POST", "/v1/auth/register",
                   body={"email": email, "password": "pw123456"})
    return body["access_token"]


def _save_spec(token, overrides=None) -> str:
    _, spec = _req("POST", "/v1/strategy-hub/specs", token,
                   {"text": ICT_PINE, "filename": "ict.pine", "title": "ICT Levels",
                    "overrides": overrides or {}})
    return spec["id"]


def _wait_scan(token, scan_id, terminal=("completed", "failed"), timeout=90) -> dict:
    deadline = time.time() + timeout
    row = {}
    while time.time() < deadline:
        _, row = _req("GET", f"/v1/scans/{scan_id}", token)
        if row.get("status") in terminal:
            return row
        time.sleep(2)
    raise AssertionError(f"scan stuck at {row.get('status')}")


def test_scan_ranks_the_universe():
    token = _register()
    spec_id = _save_spec(token)
    code, kicked = _req("POST", "/v1/scans", token, {"spec_id": spec_id})
    assert code == 202, kicked
    assert kicked["estimate"]["universe_size"] >= 20
    assert kicked["estimate"]["escalates_top_k"] == 5

    row = _wait_scan(token, kicked["id"])
    assert row["status"] == "completed", row.get("error")
    results = row["results"]
    assert results and len(results) >= 10          # fx/metal/index of the universe
    # ranked descending, every row carries a score + reasons + its class
    scores = [r["score"] for r in results]
    assert scores == sorted(scores, reverse=True)
    top = results[0]
    assert top["score"] > 0 and "asset_class" in top and "reasons" in top
    # the ICT spec is fx/metal/index → no equities in the ranked set
    assert all(r["asset_class"] in ("fx", "metal", "index") for r in results)


def test_scan_applicability_guard():
    token = _register()
    # force an equity-only spec, then scan an fx/metal/index-only universe
    spec_id = _save_spec(token, {"applicable_classes": ["equity"]})
    code, body = _req("POST", "/v1/scans", token,
                      {"spec_id": spec_id,
                       "universe": ["EURUSD", "GBPUSD", "XAUUSD", "NAS100"]})
    assert code == 422
    assert "equity" in body["detail"]


def test_scan_is_owner_scoped():
    owner = _register()
    spec_id = _save_spec(owner)
    _, kicked = _req("POST", "/v1/scans", owner, {"spec_id": spec_id})
    other = _register()
    code, _ = _req("GET", f"/v1/scans/{kicked['id']}", other)
    assert code == 404


def test_scan_worker_down_then_recovers():
    """With the scan worker down the queued job simply waits (nothing lost,
    nothing else harmed); on restart arq drains it and the scan completes."""
    token = _register()
    spec_id = _save_spec(token)
    subprocess.run(["docker", "compose", "stop", "worker-validation"],
                   capture_output=True, check=True)
    try:
        code, kicked = _req("POST", "/v1/scans", token, {"spec_id": spec_id})
        assert code == 202
        # with the scan worker down the job never runs; row stays queued
        time.sleep(8)
        _, row = _req("GET", f"/v1/scans/{kicked['id']}", token)
        assert row["status"] in ("queued", "running")
    finally:
        subprocess.run(["docker", "compose", "start", "worker-validation"],
                       capture_output=True, check=True)
    # on restart the queued job drains and completes
    row = _wait_scan(token, kicked["id"], timeout=120)
    assert row["status"] == "completed"
