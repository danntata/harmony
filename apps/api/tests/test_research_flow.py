"""Phase 3 integration: analysis → report → research/PDF/watchlist/candles.

Needs the live compose stack: HARMONY_INTEGRATION=1 pytest ...
"""

import json
import os
import time
import urllib.request
import uuid

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — set HARMONY_INTEGRATION=1", allow_module_level=True)

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")


def _req(method: str, path: str, token: str | None = None, body: dict | None = None):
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
            raw = res.read()
            return res.status, raw
    except urllib.error.HTTPError as e:
        return e.code, e.read()


@pytest.fixture(scope="module")
def token() -> str:
    email = f"flow-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    status, raw = _req("POST", "/v1/auth/register", body={"email": email, "password": "pw123456"})
    assert status == 201
    return json.loads(raw)["access_token"]


@pytest.fixture(scope="module")
def completed_ticker(token) -> str:
    ticker = f"T{uuid.uuid4().hex[:4].upper()}"
    status, raw = _req("POST", "/v1/analyses", token, {"ticker": ticker})
    assert status == 202
    analysis_id = json.loads(raw)["id"]
    deadline = time.time() + 90
    while time.time() < deadline:
        _, raw = _req("GET", f"/v1/analyses/{analysis_id}", token)
        if json.loads(raw)["status"] in ("completed", "failed"):
            break
        time.sleep(2)
    assert json.loads(raw)["status"] == "completed"
    return ticker


def test_report_persisted_with_sections_and_decision(token, completed_ticker):
    status, raw = _req("GET", f"/v1/research/{completed_ticker}", token)
    assert status == 200
    body = json.loads(raw)
    latest = body["latest"]
    assert latest is not None
    for section in ("fundamentals", "technical", "news", "sentiment"):
        assert latest["sections"].get(section), f"missing section {section}"
    assert latest["sections"]["debate"], "debate rounds missing"
    assert 1 <= latest["decision"]["rating"] <= 5
    assert len(body["history"]) >= 1


def test_pdf_export_contains_disclaimer(token, completed_ticker):
    import re
    import zlib

    status, raw = _req("GET", f"/v1/research/{completed_ticker}/report.pdf", token)
    assert status == 200
    assert raw[:5] == b"%PDF-"
    # fpdf2 flate-compresses content streams — decompress before grepping
    text = b"".join(
        zlib.decompress(m.group(1))
        for m in re.finditer(rb"stream\r?\n(.*?)endstream", raw, re.S)
        if m.group(1)[:2] == b"x\x9c"
    )
    assert b"not investment advice" in text
    assert completed_ticker.encode() in text


def test_watchlist_roundtrip_with_latest_rating(token, completed_ticker):
    status, _ = _req("PUT", f"/v1/watchlist/{completed_ticker}", token)
    assert status == 204
    _, raw = _req("GET", "/v1/watchlist", token)
    items = json.loads(raw)["items"]
    row = next(i for i in items if i["ticker"] == completed_ticker)
    assert row["decision"]["rating"] >= 1
    assert row["last_analyzed"]
    status, _ = _req("DELETE", f"/v1/watchlist/{completed_ticker}", token)
    assert status == 204
    _, raw = _req("GET", "/v1/watchlist", token)
    assert completed_ticker not in [i["ticker"] for i in json.loads(raw)["items"]]


def test_candles_stub_fallback_and_cache(token):
    # Nonsense ticker → provider returns nothing → deterministic stub
    fake = f"Z{uuid.uuid4().hex[:5].upper()}"
    status, raw = _req("GET", f"/v1/tickers/{fake}/candles", token)
    assert status == 200
    body = json.loads(raw)
    assert body["source"] == "stub"
    assert len(body["candles"]) > 100
    # Second call must come from cache
    _, raw = _req("GET", f"/v1/tickers/{fake}/candles", token)
    assert json.loads(raw)["source"] == "cache"
