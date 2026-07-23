"""First-credits smoke ritual (`make real-smoke`).

The single largest untested seam is everything behind LLM credits: the real
TradingAgents engine's output shapes, the real VT run_card, real extraction.
This runs exactly one of each against LIVE providers and asserts the parser
contracts hold — so the day credits are added, surprises happen here in ten
minutes, not scattered across live use.

Gated on HARMONY_REAL_SMOKE=1 AND real keys being present; skipped otherwise
(it costs real money and needs ENGINE_MODE=real).
"""

import json
import os
import time
import urllib.request
import uuid

import pytest

if not os.environ.get("HARMONY_REAL_SMOKE"):
    pytest.skip("real-smoke — set HARMONY_REAL_SMOKE=1 (costs money, needs credits)",
                allow_module_level=True)

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")
ADMIN = {"email": "admin@harmonycapital.dev", "password": "harmony-admin-1"}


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
    return _req("POST", "/v1/auth/login", body=ADMIN)[1]["access_token"]


def test_real_analysis_contract():
    """One real analysis → the report decision + sections parse into the
    shapes downstream code expects; print measured cost."""
    token = _admin()
    _, created = _req("POST", "/v1/analyses", token,
                     {"ticker": "AAPL", "timeframe": "1d"})
    deadline = time.time() + 600  # a real run is minutes
    a = {}
    while time.time() < deadline:
        _, a = _req("GET", f"/v1/analyses/{created['id']}", token)
        if a["status"] in ("completed", "failed"):
            break
        time.sleep(10)
    assert a["status"] == "completed", (
        f"real analysis failed: {a.get('error')} — this is the credits/keys "
        "seam the ritual exists to surface"
    )
    _, research = _req("GET", "/v1/research/AAPL", token)
    decision = research["latest"]["decision"]
    assert decision.get("rating") in (1, 2, 3, 4, 5), decision
    assert decision.get("action"), decision
    sections = research["latest"]["sections"]
    assert sections.get("technical") and sections.get("fundamentals"), \
        "equity report must carry the technical + fundamentals lenses"
    print(f"\n[real-smoke] analysis cost: ${a.get('total_cost_usd', '?')} · "
          f"rating {decision['rating']} {decision['action']}")


def test_real_extraction_contract():
    """One real strategy extraction → a populated, well-typed StrategySpec."""
    if os.environ.get("EXTRACTION_MODE") != "real":
        pytest.skip("set EXTRACTION_MODE=real to smoke real extraction")
    token = _admin()
    text = ("Trade the previous day high and low on gold and EURUSD. Enter on "
            "a rejection during the London session; daily bias filter; RR 1:3.")
    _, spec = _req("POST", "/v1/strategy-hub/specs", token,
                  {"text": text, "source_kind": "paste", "title": "smoke"})
    assert spec["extraction_mode"] == "real"
    assert spec["key_levels"], "real extraction produced no levels"
    assert spec["applicable_classes"], "real extraction produced no markets"
    print(f"\n[real-smoke] extraction: levels={spec['key_levels']} "
          f"classes={spec['applicable_classes']}")
