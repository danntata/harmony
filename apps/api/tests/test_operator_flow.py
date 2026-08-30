"""FIN-B integration: Operator API (MCP) — read tools, async trigger,
judgment writes, and the hard guardrail (NO execution tool, test-asserted).

The MCP client runs INSIDE the operator-api container (it has the `mcp`
SDK; the service publishes no ports — that's the point)."""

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

ADMIN = {"email": "admin@harmonycapital.dev", "password": "harmony-admin-1"}

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")

# execution-shaped names that must NEVER appear on the tool surface
BANNED_TOOL_TERMS = ("order", "execute", "trade", "buy", "sell", "position_open",
                     "place", "transfer", "withdraw", "deposit", "halt", "mandate")


def _mcp(script: str) -> str:
    """Run an MCP client snippet inside the operator-api container."""
    wrapper = f"""
import asyncio, json
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

async def main():
    async with streamablehttp_client(
        "http://localhost:9100/mcp",
        headers={{"Authorization": "Bearer dev-operator-token"}},
    ) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
{script}

asyncio.run(main())
"""
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "operator-api", "python", "-c", wrapper],
        capture_output=True, text=True,
    )
    assert out.returncode == 0, f"mcp client failed: {out.stderr[-800:]}"
    return out.stdout.strip()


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
    """The seeded admin of the DEFAULT tenant, deliberately.

    The operator deck is pinned to `OPERATOR_TENANT_ID` at container start
    (`harmony_operator.domain`), which defaults to the default tenant. Every
    signal `trigger_analysis` writes lands there, so reading them back through
    the web API requires a token for that same tenant. This is a deployment
    binding, not a test choice.
    """
    code, body = _req("POST", "/v1/auth/login", body=ADMIN)
    assert code == 200
    return body["access_token"]


def test_operator_api_is_not_publicly_bound():
    """Loopback only — never every interface.

    This used to assert the deck published NO ports, which was right while its
    only client was the Fincept container on the compose network. Fincept now
    reads Postgres views instead, and the surface is kept for the operator's own
    MCP clients, which run on this machine and need a host port.

    So the invariant moved rather than relaxed: what protected us was never
    "unpublished", it was "unreachable from the network". `test_token_required`
    and `test_guardrail_no_execution_tool` still hold the rest of the line.
    """
    ports = subprocess.run(["docker", "compose", "port", "operator-api", "9100"],
                           capture_output=True, text=True)
    out = ports.stdout.strip()
    if not out or out.endswith(":0"):
        return  # unpublished is still fine
    host = out.rsplit(":", 1)[0]
    assert host in ("127.0.0.1", "localhost", "[::1]"), (
        f"operator-api must not be reachable off-box: {out}"
    )


def test_token_required():
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "operator-api", "python", "-c",
         "import urllib.request\n"
         "try:\n"
         "    urllib.request.urlopen('http://localhost:9100/mcp')\n"
         "except urllib.error.HTTPError as e:\n"
         "    print(e.code)"],
        capture_output=True, text=True, check=True,
    )
    assert out.stdout.strip() == "401"


def test_guardrail_no_execution_tool():
    """Release-gate DoD: the tool surface contains no order-placing
    capability."""
    out = _mcp(
        "            tools = await session.list_tools()\n"
        "            print(json.dumps([t.name for t in tools.tools]))"
    )
    names = json.loads(out.splitlines()[-1])
    assert len(names) >= 10, names
    for name in names:
        assert not any(term in name.lower() for term in BANNED_TOOL_TERMS), (
            f"execution-shaped tool exposed: {name}"
        )
    # judgment + read tools all present
    for required in ("list_signals", "explain_signal", "get_signal_provenance",
                     "compare_signals", "trigger_analysis", "set_signal_status",
                     "attach_operator_note"):
        assert required in names


def test_trigger_analysis_acks_fast_and_completes():
    """DoD: task id in <2s, never blocks; result retrievable by that id."""
    from harmony_engine.runner import StubRunner

    anchor = datetime.now(timezone.utc).date().isoformat()
    prefix = f"OP{uuid.uuid4().hex[:3].upper()}"

    def rating(t):
        async def go():
            events = [e async for e in StubRunner(speed=0).run(t, anchor)]
            return next(e.data for e in events if e.event == "decision.final")["rating"]
        return asyncio.run(go())

    ticker = next(f"{prefix}{i:02d}" for i in range(60)
                  if rating(f"{prefix}{i:02d}") != 3)

    started = time.time()
    out = _mcp(
        f"            r = await session.call_tool('trigger_analysis', "
        f"{{'symbol': '{ticker}', 'timeframe': '1d'}})\n"
        "            print(json.dumps(json.loads(r.content[0].text)))"
    )
    elapsed = time.time() - started
    ack = json.loads(out.splitlines()[-1])
    assert "task_id" in ack, ack
    # generous overhead allowance for docker exec + client startup; the ack
    # itself is a single INSERT + enqueue
    assert elapsed < 15, f"ack took {elapsed:.1f}s end-to-end"

    token = _admin()
    deadline = time.time() + 120
    while time.time() < deadline:
        _, a = _req("GET", f"/v1/analyses/{ack['task_id']}", token)
        if a.get("status") in ("completed", "failed"):
            assert a["status"] == "completed"
            break
        time.sleep(3)
    else:
        raise AssertionError("triggered analysis never completed")

    out = _mcp(
        f"            r = await session.call_tool('list_signals', "
        f"{{'status': 'all', 'ticker': '{ticker}'}})\n"
        "            print(json.dumps(json.loads(r.content[0].text)))"
    )
    listing = json.loads(out.splitlines()[-1])
    assert listing["items"], "signal not retrievable after trigger"


def test_judgment_roundtrip_surfaces_in_web_api():
    """DoD: note + reject from the deck appear on the signal card surface
    and mark the signal automation-ineligible."""
    token = _admin()
    # judge our OWN throwaway signal — rejecting whatever happens to be the
    # tenant's newest signal breaks other suites running against the shared
    # dev tenant (a real cross-suite bug this test caused once)
    from harmony_engine.runner import StubRunner

    anchor = datetime.now(timezone.utc).date().isoformat()
    prefix = f"OJ{uuid.uuid4().hex[:3].upper()}"

    def rating(t):
        async def go():
            events = [e async for e in StubRunner(speed=0).run(t, anchor)]
            return next(e.data for e in events if e.event == "decision.final")["rating"]
        return asyncio.run(go())

    ticker = next(f"{prefix}{i:02d}" for i in range(60)
                  if rating(f"{prefix}{i:02d}") != 3)
    _, created = _req("POST", "/v1/analyses", token, {"ticker": ticker})
    deadline = time.time() + 90
    while time.time() < deadline:
        _, a = _req("GET", f"/v1/analyses/{created['id']}", token)
        if a["status"] in ("completed", "failed"):
            break
        time.sleep(2)
    _, ideas = _req("GET", f"/v1/ideas?status=all&ticker={ticker}", token)
    assert ideas["items"]
    signal_id = ideas["items"][0]["id"]

    out = _mcp(
        f"            r = await session.call_tool('attach_operator_note', "
        f"{{'signal_id': '{signal_id}', 'note': 'cross-examined in Fincept; "
        f"levels look stretched vs weekly structure'}})\n"
        "            print(json.dumps(json.loads(r.content[0].text)))\n"
        f"            r = await session.call_tool('set_signal_status', "
        f"{{'signal_id': '{signal_id}', 'status': 'reject'}})\n"
        "            print(json.dumps(json.loads(r.content[0].text)))"
    )
    last = json.loads(out.splitlines()[-1])
    assert last["operator_status"] == "reject"
    assert last["automation_excluded"] is True

    # visible on the web API surface (signal card + audit thread)
    _, ideas = _req("GET", f"/v1/ideas?status=all&ticker={ticker}", token)
    card = next(i for i in ideas["items"] if i["id"] == signal_id)
    assert card["operator_status"] == "reject"
    _, notes = _req("GET", f"/v1/ideas/{signal_id}/operator-notes", token)
    assert notes["operator_status"] == "reject"
    kinds = {n["kind"] for n in notes["items"]}
    assert {"note", "status_change"} <= kinds
    # automation ineligibility is enforced in maybe_auto_execute (guard
    # clause on operator_status == 'reject'; unit-covered in vt-c gates)
