"""FIN-A: authenticated proxy in front of the Fincept KasmVNC stream.

The fincept container publishes no ports; this router is the ONLY path to
the stream. Flow: the web app opens /v1/terminal/session?access_token=<jwt>
(EventSource-style token passing — iframes can't set headers), which
validates the Harmony JWT (admin/operator only), mints a short-lived
terminal-scoped cookie (HttpOnly, Path=/v1/terminal), and redirects into the
stream root. Every subsequent HTTP asset and the VNC WebSocket ride that
cookie.

Direction of control (docs/integration-decisions.md): Fincept is an operator
surface, never a pipeline stage — and this proxy grants VIEW access only;
order placement does not exist anywhere behind it.
"""

import os
from datetime import datetime, timedelta, timezone

import httpx
import jwt as pyjwt
from fastapi import APIRouter, HTTPException, Request, Response, WebSocket
from fastapi.responses import RedirectResponse, StreamingResponse

from ..auth import decode_token

router = APIRouter(tags=["terminal"])

FINCEPT_URL = os.environ.get("FINCEPT_URL", "http://fincept:3000")
COOKIE_NAME = "fincept_session"
SESSION_HOURS = 8
_SECRET = os.environ.get("JWT_SECRET", "dev-only-secret-change-me")

# hop-by-hop headers must not be forwarded either direction
_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
        "te", "trailers", "transfer-encoding", "upgrade", "host",
        "content-length", "content-encoding"}

# The stream is embedded in the web app's iframe (different origin in dev:
# :3000 vs :8000). The global middleware's X-Frame-Options: DENY would block
# it — pre-set frame headers here (middleware uses setdefault, so ours win);
# browsers give CSP frame-ancestors precedence over XFO.
_FRAME_ANCESTORS = "frame-ancestors 'self' " + " ".join(
    os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(",")
)


def _allow_embed(response) -> None:
    # CSP frame-ancestors is the ONLY way to allow a *specific* cross-origin
    # parent (web:3000 framing api:8000). X-Frame-Options can't express that —
    # any value (DENY/SAMEORIGIN) blocks cross-origin framing — so it must be
    # ABSENT here (Chrome honors frame-ancestors when XFO is not present).
    response.headers["Content-Security-Policy"] = _FRAME_ANCESTORS
    # Starlette MutableHeaders is case-insensitive and has no .pop(); del is
    # the supported removal. Drop XFO (ours or an upstream one) entirely.
    if "x-frame-options" in response.headers:
        del response.headers["x-frame-options"]


def _mint_session(user_id: str) -> str:
    return pyjwt.encode(
        {"sub": user_id, "purpose": "terminal",
         "exp": datetime.now(timezone.utc) + timedelta(hours=SESSION_HOURS)},
        _SECRET, algorithm="HS256",
    )


def _check_session(token: str | None) -> None:
    if not token:
        raise HTTPException(401, "terminal session required")
    try:
        claims = pyjwt.decode(token, _SECRET, algorithms=["HS256"])
    except pyjwt.PyJWTError:
        raise HTTPException(401, "terminal session expired") from None
    if claims.get("purpose") != "terminal":
        raise HTTPException(401, "not a terminal session")


@router.get("/terminal/session")
async def open_session(request: Request, access_token: str | None = None):
    """Exchange a Harmony JWT for a terminal-scoped cookie and enter the
    stream. Operator surface → admin roles only."""
    if not access_token:
        # optional param so anonymous hits get a proper 401, not a 422
        raise HTTPException(401, "authentication required")
    try:
        ctx = decode_token(access_token)
    except pyjwt.PyJWTError:
        raise HTTPException(401, "invalid token") from None
    if ctx.role not in ("admin", "super_admin"):
        raise HTTPException(403, "the operator terminal is admin-only")
    if await request.app.state.redis.exists(f"revoked:{ctx.user_id}"):
        raise HTTPException(401, "account no longer exists")
    response = RedirectResponse(url="/v1/terminal/", status_code=302)
    _allow_embed(response)
    # The stream lives in a cross-site iframe (web :3000 embedding api :8000):
    # Lax cookies are omitted there, so this must be None+Secure. localhost is
    # a trustworthy origin (browsers accept Secure cookies over dev http);
    # production serves HTTPS regardless.
    # Path is "/" (not /v1/terminal): KasmVNC's client opens its VNC socket
    # at the ROOT path /websockify, which must carry this cookie too. The
    # cookie is still name-scoped and only ever checked by terminal routes.
    response.set_cookie(
        COOKIE_NAME, _mint_session(str(ctx.user_id)),
        max_age=SESSION_HOURS * 3600, httponly=True, samesite="none",
        secure=True, path="/",
    )
    # CHIPS (Chrome 114+): partition this cookie to the embedding top-level
    # site so the cross-site iframe still receives it even when the browser
    # blocks third-party cookies (Chrome's default). Appended manually to stay
    # independent of the installed Starlette's set_cookie signature.
    sc = response.headers.get("set-cookie")
    if sc and "Partitioned" not in sc:
        response.headers["set-cookie"] = sc + "; Partitioned"
    return response


async def _bridge_ws(websocket: WebSocket, upstream_path: str) -> None:
    """Cookie-auth then pump frames both directions until either side closes."""
    import asyncio

    import websockets as ws_client

    try:
        _check_session(websocket.cookies.get(COOKIE_NAME))
    except HTTPException:
        await websocket.close(code=4401)
        return

    subprotocols = websocket.headers.get("sec-websocket-protocol")
    requested = [p.strip() for p in subprotocols.split(",")] if subprotocols else []
    upstream_url = FINCEPT_URL.replace("http://", "ws://", 1) + "/" + upstream_path
    if websocket.url.query:
        upstream_url += f"?{websocket.url.query}"
    try:
        async with ws_client.connect(
            upstream_url, subprotocols=requested or None, max_size=2 ** 24,
            # KasmVNC's Xvnc rejects Origin-less handshakes (verified live)
            origin=FINCEPT_URL,
            # ...and never answers protocol pings — default keepalive would
            # kill the stream with 1011 after ~40s. The bridge stays passive;
            # liveness belongs to the endpoints.
            ping_interval=None,
        ) as upstream:
            await websocket.accept(subprotocol=upstream.subprotocol)

            async def pump_client_to_upstream():
                while True:
                    message = await websocket.receive()
                    if message.get("type") == "websocket.disconnect":
                        return
                    if message.get("bytes") is not None:
                        await upstream.send(message["bytes"])
                    elif message.get("text") is not None:
                        await upstream.send(message["text"])

            async def pump_upstream_to_client():
                async for frame in upstream:
                    if isinstance(frame, bytes):
                        await websocket.send_bytes(frame)
                    else:
                        await websocket.send_text(frame)

            done, pending = await asyncio.wait(
                [asyncio.create_task(pump_client_to_upstream()),
                 asyncio.create_task(pump_upstream_to_client())],
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
    except Exception:  # noqa: BLE001 — stream teardown is normal churn
        pass
    finally:
        try:
            await websocket.close()
        except RuntimeError:
            pass


@router.websocket("/terminal/{path:path}")
async def terminal_ws(websocket: WebSocket, path: str):
    """All KasmVNC sockets (VNC websockify + audio/files socket.io). The
    container serves under SUBFOLDER=/v1/terminal/, so upstream paths match
    ours exactly — pure pass-through."""
    await _bridge_ws(websocket, f"v1/terminal/{path}")


# kept for compose setups without SUBFOLDER; harmless otherwise
root_router = APIRouter(tags=["terminal"])


@root_router.websocket("/websockify")
async def vnc_ws(websocket: WebSocket):
    await _bridge_ws(websocket, "websockify")


@router.api_route("/terminal/{path:path}", methods=["GET", "POST", "PUT", "HEAD"])
async def terminal_http(request: Request, path: str):
    """Cookie-authed reverse proxy for the KasmVNC web client assets.
    Upstream serves under the same /v1/terminal prefix (SUBFOLDER)."""
    _check_session(request.cookies.get(COOKIE_NAME))
    upstream = f"{FINCEPT_URL}/v1/terminal/{path}"
    if request.url.query:
        upstream += f"?{request.url.query}"
    headers = {k: v for k, v in request.headers.items() if k.lower() not in _HOP}
    client = httpx.AsyncClient(timeout=httpx.Timeout(30, read=120))
    try:
        req = client.build_request(
            request.method, upstream, headers=headers,
            content=await request.body() or None,
        )
        res = await client.send(req, stream=True)
    except httpx.HTTPError:
        await client.aclose()
        raise HTTPException(502, "terminal container unreachable") from None
    out_headers = {k: v for k, v in res.headers.items() if k.lower() not in _HOP}
    # HTML documents must never be cached: kclient renders its page server-side
    # with the CURRENT SUBFOLDER config — a cached copy points the VNC socket
    # at a stale path and the stream silently never connects. Assets may cache.
    if "text/html" in out_headers.get("content-type", ""):
        out_headers["Cache-Control"] = "no-store"

    async def body():
        try:
            async for chunk in res.aiter_bytes():
                yield chunk
        finally:
            await res.aclose()
            await client.aclose()

    if request.method == "HEAD" or res.status_code in (204, 304):
        await res.aclose()
        await client.aclose()
        response = Response(status_code=res.status_code, headers=out_headers)
        _allow_embed(response)
        return response
    response = StreamingResponse(body(), status_code=res.status_code,
                                 headers=out_headers)
    _allow_embed(response)
    return response
