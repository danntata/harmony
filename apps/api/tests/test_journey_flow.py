"""PS-E — the Journey endpoints over HTTP: the board feed and a single
signal's journey both compose the six ordered stages from real rows.
"""

import json
import os
import urllib.request

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — needs API + Postgres", allow_module_level=True)

# No per-suite tenant: this suite only READS the journey board and asserts it
# is non-empty, so it needs a tenant that already has signals — the seeded
# default one. It writes no tenant-wide config.

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")
ADMIN = {"email": "admin@harmonycapital.dev", "password": "harmony-admin-1"}
STAGES = ["generation", "validation", "gate", "operator", "execution", "outcome"]


def _req(method, path, token=None):
    req = urllib.request.Request(
        f"{API}{path}",
        headers={"Authorization": f"Bearer {token}"} if token else {},
        method=method,
    )
    with urllib.request.urlopen(req) as res:
        return res.status, json.loads(res.read() or b"{}")


def _token():
    req = urllib.request.Request(
        f"{API}/v1/auth/login", data=json.dumps(ADMIN).encode(),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req) as res:
        return json.loads(res.read())["access_token"]


def test_board_feed_has_stage_meta_and_current_stage_per_item():
    t = _token()
    code, board = _req("GET", "/v1/journey?limit=20", t)
    assert code == 200
    assert [s["key"] for s in board["stages"]] == STAGES
    assert board["items"], "expected some signals on the board"
    for it in board["items"]:
        assert it["current_stage"] in STAGES
        # every item carries all six stages, correctly ordered
        assert [s["key"] for s in it["stages"]] == STAGES


def test_single_signal_journey_is_complete_and_ordered():
    t = _token()
    _, board = _req("GET", "/v1/journey?limit=1", t)
    sid = board["items"][0]["signal"]["id"]
    code, j = _req("GET", f"/v1/journey/{sid}", t)
    assert code == 200
    assert [s["key"] for s in j["stages"]] == STAGES
    # generation is done by construction (a signal implies a completed run)
    gen = next(s for s in j["stages"] if s["key"] == "generation")
    assert gen["status"] in ("done", "failed")
    assert j["current_stage"] in STAGES


def test_board_is_filterable_via_ps_d_grammar():
    t = _token()
    _, allb = _req("GET", "/v1/journey?limit=200", t)
    _, sells = _req("GET", "/v1/journey?limit=200&direction=sell", t)
    assert all(it["signal"]["direction"] == "sell" for it in sells["items"])
    assert len(sells["items"]) <= len(allb["items"])
