"""VT-D integration: Alpha Zoo bridge against the live sidecar (keyless —
benches are factor math + public data, no LLM involved).

Slow suite: one real sp500 bench (~3-4 min, Yahoo download). The
container-death case runs after it so the stack ends healthy.
"""

import json
import os
import subprocess
import time
import urllib.request

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — set HARMONY_INTEGRATION=1", allow_module_level=True)

from _tenants import provision_tenant  # noqa: E402  (after the skip guard)

TENANT = provision_tenant("alpha")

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


def _admin():
    # Own tenant: the bench quota is per tenant per day, so a shared tenant
    # meant one suite's runs could exhaust another's allowance.
    return TENANT.admin_token


def _reset_quota():
    """The bench quota is per tenant per DAY — repeated suite runs against the
    same dev stack exhaust it, which is the quota working as designed. Tests
    reset today's counter so each run starts fresh."""
    import datetime

    # the API stamps the key with ITS date (UTC container clock) — clear the
    # local date and both UTC neighbours so timezones can't fake a full quota
    days = {
        datetime.date.today(),
        datetime.datetime.now(datetime.timezone.utc).date(),
        datetime.datetime.now(datetime.timezone.utc).date() + datetime.timedelta(days=1),
    }
    keys = [f"alphaquota:00000000-0000-0000-0000-000000000001:{d.isoformat()}"
            for d in days]
    subprocess.run(
        ["docker", "compose", "exec", "-T", "redis", "redis-cli", "DEL", *keys],
        capture_output=True, check=True,
    )


def test_catalog_lists_the_zoo():
    token = _admin()
    code, cat = _req("GET", "/v1/alpha/catalog", token)
    assert code == 200
    assert cat["total"] >= 400, f"expected the full zoo, got {cat['total']}"
    sample = cat["alphas"][0]
    assert {"id", "zoo", "theme", "universe"} <= set(sample)


def test_fx_universe_refused_with_explanation():
    token = _admin()
    code, body = _req("POST", "/v1/alpha/bench", token, {
        "zoo": "gtja191", "universe": "my-fx-watchlist", "period": "2024-2025",
    })
    assert code == 422
    assert "univers" in body["detail"].lower(), body  # explanation, not a bad number


def test_bench_completes_and_persists_ranked_results():
    _reset_quota()
    token = _admin()
    code, kicked = _req("POST", "/v1/alpha/bench", token, {
        "zoo": "academic", "universe": "sp500", "period": "2024-2025",
    })
    assert code == 202, kicked
    assert kicked["estimate"]["factors"] == 10
    bench_id = kicked["id"]

    deadline = time.time() + 420
    row = {}
    while time.time() < deadline:
        _, row = _req("GET", f"/v1/alpha/bench/{bench_id}", token)
        if row["status"] in ("completed", "failed"):
            break
        time.sleep(10)
    assert row["status"] == "completed", row.get("error")
    assert row["progress_total"] == 10 and row["progress_done"] == 10
    results = row["results"]
    assert results and "top5_by_ir" in results
    top = results["top5_by_ir"]
    assert len(top) >= 3 and all("ir" in r and "ic_mean" in r for r in top)
    # ranked by IR (categorisation alive/reversed/dead present)
    irs = [r["ir"] for r in top]
    assert irs == sorted(irs, reverse=True)
    assert {"alive", "reversed", "dead"} <= set(results)


def test_container_death_mid_bench_leaves_clean_failed_state():
    """A dead sidecar leaves the bench row `failed` with a diagnostic and the
    platform otherwise healthy. The container is stopped BEFORE kickoff: a
    warm-panel bench finishes in ~20s, so killing it mid-run is an unwinnable
    race in CI — the failure path exercised (kickoff/stream error → failed)
    is the same one a mid-run death takes."""
    _reset_quota()
    token = _admin()
    subprocess.run(["docker", "compose", "stop", "vibetrading"],
                   capture_output=True, check=True)
    try:
        code, kicked = _req("POST", "/v1/alpha/bench", token, {
            "zoo": "gtja191", "universe": "sp500", "period": "2024-2025",
        })
        assert code == 202
        bench_id = kicked["id"]
        deadline = time.time() + 120
        row = {}
        while time.time() < deadline:
            _, row = _req("GET", f"/v1/alpha/bench/{bench_id}", token)
            if row["status"] == "failed":
                break
            time.sleep(5)
        assert row["status"] == "failed" and row["error"], row
    finally:
        subprocess.run(["docker", "compose", "start", "vibetrading"],
                       capture_output=True, check=True)
