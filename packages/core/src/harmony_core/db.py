import os

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

# SSE event stream conventions shared by api (subscriber) and worker (publisher).
TERMINAL_EVENTS = {"analysis.completed", "analysis.failed", "analysis.canceled"}


def channel_for(analysis_id) -> str:
    return f"analysis:{analysis_id}"


def make_engine() -> AsyncEngine:
    # Sized for many short-lived sessions (SSE replays, request handlers).
    # Streaming endpoints must never hold a session open across the stream —
    # see the Phase 12 load-test finding in apps/api routers/analyses.py.
    return create_async_engine(
        os.environ["DATABASE_URL"],
        pool_pre_ping=True,
        pool_size=int(os.environ.get("DB_POOL_SIZE", "10")),
        max_overflow=int(os.environ.get("DB_MAX_OVERFLOW", "20")),
        pool_timeout=int(os.environ.get("DB_POOL_TIMEOUT", "10")),
    )


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker:
    return async_sessionmaker(engine, expire_on_commit=False)
