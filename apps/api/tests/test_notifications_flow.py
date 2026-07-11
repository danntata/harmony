"""Phase 5 integration: in-app feed, email via MailHog, preferences, signals.

Needs the live compose stack (incl. mailhog): HARMONY_INTEGRATION=1 pytest ...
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
MAILHOG = os.environ.get("HARMONY_MAILHOG_URL", "http://localhost:8025")


def _req(method: str, path: str, token: str | None = None, body: dict | None = None,
         base: str = API):
    req = urllib.request.Request(
        f"{base}{path}",
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
        method=method,
    )
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, res.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _register(email: str) -> str:
    status, raw = _req("POST", "/v1/auth/register", body={"email": email, "password": "pw123456"})
    assert status == 201
    return json.loads(raw)["access_token"]


def _run_analysis(token: str, ticker: str) -> None:
    status, raw = _req("POST", "/v1/analyses", token, {"ticker": ticker})
    assert status == 202
    analysis_id = json.loads(raw)["id"]
    deadline = time.time() + 90
    while time.time() < deadline:
        _, raw = _req("GET", f"/v1/analyses/{analysis_id}", token)
        if json.loads(raw)["status"] in ("completed", "failed"):
            return
        time.sleep(2)
    raise AssertionError("analysis did not finish in time")


def _mailhog_messages_to(email: str) -> list:
    _, raw = _req("GET", f"/api/v2/search?kind=to&query={email}", base=MAILHOG)
    return json.loads(raw).get("items", [])


def test_analysis_complete_notifies_in_app_and_email():
    email = f"notif-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    token = _register(email)
    _run_analysis(token, f"N{uuid.uuid4().hex[:4].upper()}")

    deadline = time.time() + 20
    feed = {}
    while time.time() < deadline:
        _, raw = _req("GET", "/v1/notifications", token)
        feed = json.loads(raw)
        if feed.get("unread"):
            break
        time.sleep(1)
    assert feed["unread"] >= 1
    titles = [i["title"] for i in feed["items"]]
    assert any("deep-dive is ready" in t for t in titles)

    mails = _mailhog_messages_to(email)
    assert mails, "no email arrived in MailHog"
    assert "ready" in mails[0]["Content"]["Headers"]["Subject"][0]

    # mark-read clears the badge
    _req("POST", "/v1/notifications/read", token, {})
    _, raw = _req("GET", "/v1/notifications", token)
    assert json.loads(raw)["unread"] == 0


def test_email_preference_off_suppresses_email_but_not_feed():
    email = f"notif-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    token = _register(email)
    status, _ = _req(
        "PUT", "/v1/notification-preferences", token,
        {"notif_type": "analysis_complete", "channel": "email", "enabled": False},
    )
    assert status == 204
    _run_analysis(token, f"N{uuid.uuid4().hex[:4].upper()}")

    deadline = time.time() + 20
    while time.time() < deadline:
        _, raw = _req("GET", "/v1/notifications", token)
        if json.loads(raw).get("unread"):
            break
        time.sleep(1)
    assert json.loads(raw)["unread"] >= 1, "in-app feed must still receive it"
    assert not _mailhog_messages_to(email), "email should have been suppressed"


def test_watchlist_signal_notifies_watcher():
    watcher_email = f"watch-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    runner_email = f"runner-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    watcher = _register(watcher_email)
    runner = _register(runner_email)

    # Find a ticker whose deterministic stub verdict is a conviction call (≠3)
    ticker = None
    for _ in range(6):
        candidate = f"S{uuid.uuid4().hex[:4].upper()}"
        _req("PUT", f"/v1/watchlist/{candidate}", watcher)
        _run_analysis(runner, candidate)
        _, raw = _req("GET", f"/v1/research/{candidate}", runner)
        rating = json.loads(raw)["latest"]["decision"].get("rating")
        if rating and rating != 3:
            ticker = candidate
            break
        _req("DELETE", f"/v1/watchlist/{candidate}", watcher)
    assert ticker, "no conviction verdict in 6 tries (statistically ~0)"

    deadline = time.time() + 20
    got = False
    while time.time() < deadline and not got:
        _, raw = _req("GET", "/v1/notifications", watcher)
        got = any(
            i["notif_type"] == "signal" and ticker in i["title"]
            for i in json.loads(raw)["items"]
        )
        time.sleep(1)
    assert got, "watcher never received the signal notification"


def test_notifications_require_auth():
    status, _ = _req("GET", "/v1/notifications")
    assert status == 401
