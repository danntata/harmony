"""VT-C: execution events terminate the notification pipeline.

DoD slice provable without LLM credits: a full demo cycle (fill → TP close)
produces a correctly ordered, deduplicated in-app thread AND emails that
sail through quiet hours (execution is URGENT). Push shares the same
urgency gate; the OS-level push check remains a [!] manual item.
"""

import json
import os
import subprocess
import time
import urllib.request
from datetime import datetime, timezone

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — set HARMONY_INTEGRATION=1", allow_module_level=True)

# No tenant of its own — it borrows test_execution_flow's, since it exercises
# that suite's signal and execution config end to end.

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")
MAILHOG = os.environ.get("MAILHOG_URL", "http://localhost:8025")


def _req(method, path, token=None, body=None, base=API):
    req = urllib.request.Request(
        f"{base}{path}",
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
    return out.stdout.strip()


def test_execution_thread_ordered_deduped_and_quiet_hours_exempt():
    # Reuse the execution suite's fixtures AND its tenant — the signal, the
    # execution config and the notification settings all have to belong to one
    # tenant for the thread to exist at all.
    from test_execution_flow import (  # noqa: PLC0415
        TENANT as EXEC_TENANT,
        _admin_token,
        _configure,
        _make_signal,
    )

    member = EXEC_TENANT.member()
    email, token = member.email, member.token  # the thread is read by address

    # quiet hours covering RIGHT NOW (UTC default tz) — execution must ignore them
    now_h = datetime.now(timezone.utc).hour
    code, _ = _req("PUT", "/v1/notification-settings", token,
                   {"quiet_hours_start": now_h, "quiet_hours_end": (now_h + 2) % 24})
    assert code == 204

    signal_id, ticker = _make_signal(token)
    _configure(_admin_token(), ticker)

    # fill
    _, intent = _req("POST", f"/v1/ideas/{signal_id}/execute", token, {"risk_pct": 0.5})
    code, order = _req("POST", "/v1/execution/confirm", token,
                       {"intent_token": intent["intent_token"]})
    assert code == 201 and order["status"] == "filled"

    def _thread():
        return _sql(
            "SELECT n.title FROM notifications n JOIN users u ON u.id = n.user_id "
            f"WHERE u.email = '{email}' AND n.notif_type = 'execution' "
            "ORDER BY n.created_at"
        ).splitlines()

    deadline = time.time() + 60
    while time.time() < deadline and len(_thread()) < 1:
        time.sleep(2)
    thread = _thread()
    assert len(thread) == 1 and "filled" in thread[0], thread

    # force TP touch → evaluator closes → second thread event
    pos_id = _sql(f"SELECT id FROM paper_positions WHERE order_id = '{order['order_id']}'")
    entry, units = map(float, _sql(
        f"SELECT entry_price || ' ' || units FROM paper_positions WHERE id='{pos_id}'"
    ).split())
    tp = round(entry * (0.995 if units > 0 else 1.005), 6)
    _sql(f"UPDATE paper_positions SET take_profit = {tp} WHERE id = '{pos_id}'")
    _req("POST", "/v1/admin/paper/evaluate", _admin_token())

    deadline = time.time() + 90
    while time.time() < deadline and len(_thread()) < 2:
        time.sleep(3)
    thread = _thread()
    assert len(thread) == 2, thread
    assert "filled" in thread[0] and "closed" in thread[1]  # ordered

    # dedup: a second evaluator pass must not re-notify a closed position
    _req("POST", "/v1/admin/paper/evaluate", _admin_token())
    time.sleep(8)
    assert len(_thread()) == 2, "duplicate close notification"

    # email sailed through quiet hours (MailHog dev sink)
    deadline = time.time() + 30
    hits = 0
    while time.time() < deadline:
        _, inbox = _req("GET", f"/api/v2/search?kind=to&query={email}", base=MAILHOG)
        hits = inbox.get("total", 0)
        if hits >= 2:
            break
        time.sleep(3)
    assert hits >= 2, f"expected fill+close emails despite quiet hours, got {hits}"
