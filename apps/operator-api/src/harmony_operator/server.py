"""Operator API MCP server (FIN-B) — thin transport over domain.py.

Tool surface = read + judge. There is deliberately NO order-placing tool and
no import of any execution module; the release gate asserts this file's tool
list stays clean. Fincept (or any MCP client) can inspect, explain, compare,
trigger analyses, and record operator judgment — execution happens only in
Harmony's audited two-tap flow.

Transport: streamable HTTP (falls back to SSE on older SDKs), bound to the
compose network only; a shared bearer token (OPERATOR_TOKEN) guards the
endpoint as a second layer.
"""

import os

import redis.asyncio as aioredis
from mcp.server.fastmcp import FastMCP

from . import domain

mcp = FastMCP(
    "harmony-operator",
    instructions=(
        "Harmony Capital operator surface: read signals/threads/provenance, "
        "trigger analyses (async task id), and record operator judgment "
        "(status + notes). This API cannot place orders — execution exists "
        "only inside Harmony's two-tap demo flow."
    ),
)

_redis = None


async def _get_redis():
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(
            os.environ.get("REDIS_URL", "redis://redis:6379"),
            decode_responses=True,
        )
    return _redis


@mcp.tool()
async def list_signals(status: str = "active", ticker: str | None = None,
                       limit: int = 50) -> dict:
    """List signals. status: active | closed | contested | all. Contested =
    the AI fund and the quant desk disagree materially, or an operator
    flagged needs_review/escalate."""
    return await domain.list_signals(status=status, ticker=ticker, limit=limit)


@mcp.tool()
async def get_signal_thread(signal_id: str) -> dict:
    """Full lifecycle thread for one signal: thesis → validation → orders →
    fills → operator notes."""
    return await domain.get_signal_thread(signal_id)


@mcp.tool()
async def explain_signal(signal_id: str) -> dict:
    """Structured per-lens breakdown (technical, fundamental, news,
    sentiment, risk, debate, decision, validation) shaped for panels."""
    return await domain.explain_signal(signal_id)


@mcp.tool()
async def compare_signals(symbol: str, limit: int = 12) -> dict:
    """Same instrument across time — how rating/confidence/conviction and
    outcomes evolved."""
    return await domain.compare_signals(symbol, limit=limit)


@mcp.tool()
async def get_signal_provenance(signal_id: str) -> dict:
    """The generation graph (agents → debate → decision → signal →
    validation) as node/edge lists for graph rendering."""
    return await domain.get_signal_provenance(signal_id)


@mcp.tool()
async def get_report(ticker: str) -> dict:
    """Latest full research report for a ticker."""
    return await domain.get_report(ticker)


@mcp.tool()
async def get_demo_positions() -> dict:
    """Demo (paper) positions — read-only view of the audited execution
    path's results."""
    return await domain.get_demo_positions()


@mcp.tool()
async def get_performance(cohort: str | None = None) -> dict:
    """Paper execution performance by instrument cohort."""
    return await domain.get_performance(cohort)


@mcp.tool()
async def trigger_analysis(symbol: str, timeframe: str = "1d") -> dict:
    """Fire-and-forget deep-dive: returns a task_id immediately (<2s); the
    run completes out of band. Poll list_signals / get_signal_thread."""
    return await domain.trigger_analysis(symbol, timeframe,
                                         redis=await _get_redis())


@mcp.tool()
async def set_signal_status(signal_id: str, status: str) -> dict:
    """Operator judgment: approve | reject | needs_review | escalate |
    archive. reject removes the signal from automation eligibility."""
    return await domain.set_signal_status(signal_id, status,
                                          author="fincept-operator")


@mcp.tool()
async def attach_operator_note(signal_id: str, note: str) -> dict:
    """Attach a versioned operator note to a signal (institutional memory —
    surfaced on the signal card and audit thread)."""
    return await domain.attach_operator_note(signal_id, note,
                                             author="fincept-operator")


def build_app():
    """ASGI app with bearer-token gating (second layer behind the network
    boundary)."""
    token = os.environ.get("OPERATOR_TOKEN", "")
    try:
        inner = mcp.streamable_http_app()
    except AttributeError:  # older SDK
        inner = mcp.sse_app()

    async def app(scope, receive, send):
        if scope["type"] == "http" and token:
            headers = dict(scope.get("headers") or [])
            supplied = (headers.get(b"authorization") or b"").decode()
            if supplied != f"Bearer {token}":
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"application/json")]})
                await send({"type": "http.response.body",
                            "body": b'{"error": "operator token required"}'})
                return
        await inner(scope, receive, send)

    return app


app = build_app()
