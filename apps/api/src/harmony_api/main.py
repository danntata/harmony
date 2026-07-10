import os
from contextlib import asynccontextmanager

import redis.asyncio as aioredis
from arq import create_pool
from arq.connections import RedisSettings
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from harmony_core.db import make_engine, make_session_factory
from harmony_core.models import Base

from .routers import analyses


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = make_engine()
    # Scaffold-only: create tables on boot. Replaced by alembic (infra/migrations).
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app.state.db = make_session_factory(engine)
    app.state.redis = aioredis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    app.state.arq = await create_pool(RedisSettings.from_dsn(os.environ["REDIS_URL"]))
    yield
    await app.state.arq.aclose()
    await app.state.redis.aclose()
    await engine.dispose()


app = FastAPI(title="Harmony API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/healthz")
async def healthz():
    return {"ok": True}


app.include_router(analyses.router, prefix="/v1")
