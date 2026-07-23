import os
from contextlib import asynccontextmanager

import redis.asyncio as aioredis
from arq import create_pool
from arq.connections import RedisSettings
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from harmony_core.db import make_engine, make_session_factory

from .routers import (
    account,
    admin,
    alpha,
    analyses,
    auth,
    dashboard,
    execution,
    ideas,
    integrations,
    journey,
    lab,
    markets,
    notifications,
    performance,
    portfolios,
    presets,
    public,
    research,
    scans,
    shadow,
    strategy_hub,
    terminal,
    watchlist,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not os.environ.get("JWT_SECRET"):
        raise RuntimeError("JWT_SECRET is required")
    # Schema is applied by `alembic upgrade head` in the container entrypoint.
    engine = make_engine()
    app.state.db = make_session_factory(engine)
    app.state.redis = aioredis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    app.state.arq = await create_pool(RedisSettings.from_dsn(os.environ["REDIS_URL"]))
    # PS-A: repopulate redis with stored integration ciphertext (PG is truth)
    from .routers.integrations import sync_integrations_to_redis

    await sync_integrations_to_redis(app.state.db, app.state.redis)
    yield
    await app.state.arq.aclose()
    await app.state.redis.aclose()
    await engine.dispose()


app = FastAPI(title="Harmony API", version="0.2.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    # The Terminal stream is deliberately framed by the web app (a different
    # origin), so it must NOT carry X-Frame-Options — the terminal router sets
    # a CSP frame-ancestors allow-list instead. Everything else stays DENY.
    path = request.url.path
    if not (path.startswith("/v1/terminal") or path == "/websockify"):
        response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Cache-Control", "no-store")  # API responses are private
    return response


@app.get("/healthz")
async def healthz():
    return {"ok": True}


app.include_router(auth.router, prefix="/v1")
app.include_router(public.router, prefix="/v1")
app.include_router(analyses.router, prefix="/v1")
app.include_router(research.router, prefix="/v1")
app.include_router(watchlist.router, prefix="/v1")
app.include_router(notifications.router, prefix="/v1")
app.include_router(portfolios.router, prefix="/v1")
app.include_router(dashboard.router, prefix="/v1")
app.include_router(admin.router, prefix="/v1")
app.include_router(ideas.router, prefix="/v1")
app.include_router(presets.router, prefix="/v1")
app.include_router(journey.router, prefix="/v1")
app.include_router(performance.router, prefix="/v1")
app.include_router(markets.router, prefix="/v1")
app.include_router(lab.router, prefix="/v1")
app.include_router(account.router, prefix="/v1")
app.include_router(execution.router, prefix="/v1")
app.include_router(alpha.router, prefix="/v1")
app.include_router(integrations.router, prefix="/v1")
app.include_router(shadow.router, prefix="/v1")
app.include_router(strategy_hub.router, prefix="/v1")
app.include_router(scans.router, prefix="/v1")
app.include_router(terminal.router, prefix="/v1")
app.include_router(terminal.root_router)  # /websockify — see terminal.py
