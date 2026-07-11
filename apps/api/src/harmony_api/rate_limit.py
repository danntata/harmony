import os
import uuid

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from harmony_core.models import Analysis

DAY_SECONDS = 86_400


def _per_day_limit() -> int:
    return int(os.environ.get("ANALYSES_PER_USER_PER_DAY", "25"))


def _concurrent_limit() -> int:
    return int(os.environ.get("TENANT_CONCURRENT_ANALYSES", "3"))


async def check_user_daily_limit(redis, user_id: uuid.UUID) -> None:
    """Fixed daily window in Redis; key expires with the window."""
    key = f"ratelimit:analyses:{user_id}"
    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, DAY_SECONDS)
    if count > _per_day_limit():
        ttl = await redis.ttl(key)
        raise HTTPException(
            429,
            detail=f"daily analysis limit reached ({_per_day_limit()}/day)",
            headers={"Retry-After": str(max(ttl, 60))},
        )


async def check_tenant_concurrency(session: AsyncSession, tenant_id: uuid.UUID) -> None:
    running = (
        await session.execute(
            select(func.count())
            .select_from(Analysis)
            .where(Analysis.status.in_(("queued", "running")))
        )
    ).scalar_one()
    if running >= _concurrent_limit():
        raise HTTPException(
            429,
            detail=f"tenant concurrent-analysis cap reached ({_concurrent_limit()})",
            headers={"Retry-After": "60"},
        )
