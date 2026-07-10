import os

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

# SSE event stream conventions shared by api (subscriber) and worker (publisher).
TERMINAL_EVENTS = {"analysis.completed", "analysis.failed", "analysis.canceled"}


def channel_for(analysis_id) -> str:
    return f"analysis:{analysis_id}"


def make_engine() -> AsyncEngine:
    return create_async_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker:
    return async_sessionmaker(engine, expire_on_commit=False)
