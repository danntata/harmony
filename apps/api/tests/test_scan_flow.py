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


def _sql(query: str) -> str:
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "harmony",
         "-d", "harmony", "-t", "-A", "-c", query],
        capture_output=True, text=True, check=True,
    )
    return out.stdout.strip()


def test_escalate_runs_top_k_and_rolls_up():
    """SIH-C: the funnel closes — only the top-K escalate to the real debate,
    and their verdicts roll up onto the scan."""
    token = _register()
    spec_id = _save_spec(token)
    _, kicked = _req("POST", "/v1/scans", token, {"spec_id": spec_id, "top_k": 3})
    scan_id = kicked["id"]
    row = _wait_scan(token, scan_id)
    assert row["status"] == "completed"
    applicable = [r for r in row["results"] if r["score"] > 0]
    assert len(applicable) > 3, "need more matches than top_k to prove the funnel"

    code, esc = _req("POST", f"/v1/scans/{scan_id}/escalate", token)
    assert code == 202, esc
    assert esc["escalated"] == 3 and esc["already"] is False

    # EXACTLY top_k analyses were created for this scan — not the whole universe
    n = _sql(f"SELECT count(*) FROM analyses WHERE scan_id = '{scan_id}'")
    assert n == "3", f"expected 3 escalated analyses, got {n}"
    src = _sql(f"SELECT DISTINCT source FROM analyses WHERE scan_id = '{scan_id}'")
    assert src == "scan"

    # wait for the debates to land and roll up onto the scan
    deadline = time.time() + 200
    while time.time() < deadline:
        _, s = _req("GET", f"/v1/scans/{scan_id}", token)
        esc_rows = s.get("escalations", [])
        if esc_rows and all(e["status"] in ("completed", "failed") for e in esc_rows):
            break
        time.sleep(4)
    assert len(esc_rows) == 3
    assert all(e["status"] == "completed" for e in esc_rows)
    # each carries a PM rating (1–5) drilled from its report
    assert all(isinstance(e["rating"], int) and 1 <= e["rating"] <= 5 for e in esc_rows)
    # idempotent: a second escalate does not double-run
    code, again = _req("POST", f"/v1/scans/{scan_id}/escalate", token)
    assert again["already"] is True
    assert _sql(f"SELECT count(*) FROM analyses WHERE scan_id = '{scan_id}'") == "3"


def test_escalate_before_scan_completes_is_rejected():
    token = _register()
    spec_id = _save_spec(token)
    _, kicked = _req("POST", "/v1/scans", token, {"spec_id": spec_id})
    # immediately (scan still queued/running)
    code, _ = _req("POST", f"/v1/scans/{kicked['id']}/escalate", token)
    assert code in (409, 202)  # 409 if not yet done; 202 only if it already finished
    _wait_scan(token, kicked["id"])  # let it finish so the stack is clean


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
