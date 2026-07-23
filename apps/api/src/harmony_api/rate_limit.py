import logging
import os
import uuid

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from harmony_core.models import Analysis

log = logging.getLogger("harmony.security")

DAY_SECONDS = 86_400

# ── login brute-force protection (PS-F) ───────────────────────────────────
# The one real gap for a public VPS: /auth/login had no rate limit. Track
# failures per (email, ip) in Redis; after a threshold, lock out with
# exponential backoff. Failed attempts are audited to the security log.
LOGIN_LOCK_BASE = 30      # seconds — first lockout after the threshold
LOGIN_LOCK_MAX = 3_600    # cap a single lockout at one hour


def _login_threshold() -> int:
    return int(os.environ.get("LOGIN_MAX_ATTEMPTS", "5"))


def _login_window() -> int:
    return int(os.environ.get("LOGIN_ATTEMPT_WINDOW", "900"))  # 15 min


def _keys(email: str, ip: str) -> tuple[str, str]:
    email = (email or "").lower()
    return f"login:fail:{email}:{ip}", f"login:lock:{email}:{ip}"


async def check_login_lock(redis, email: str, ip: str) -> None:
    """Raise 429 (with Retry-After) if this (email, ip) is currently locked."""
    _, lock_key = _keys(email, ip)
    ttl = await redis.ttl(lock_key)
    if ttl and ttl > 0:
        raise HTTPException(
            429,
            detail="too many failed login attempts — try again later",
            headers={"Retry-After": str(ttl)},
        )


async def record_login_failure(redis, email: str, ip: str) -> int:
    """Count a failed attempt; arm an exponential-backoff lockout past the
    threshold. Returns the running failure count. Audited."""
    fail_key, lock_key = _keys(email, ip)
    n = await redis.incr(fail_key)
    if n == 1:
        await redis.expire(fail_key, _login_window())
    threshold = _login_threshold()
    if n >= threshold:
        backoff = min(LOGIN_LOCK_MAX, LOGIN_LOCK_BASE * (2 ** (n - threshold)))
        await redis.set(lock_key, "1", ex=backoff)
        log.warning("login lockout: email=%s ip=%s failures=%d backoff=%ds",
                    email, ip, n, backoff)
    else:
        log.warning("login failure: email=%s ip=%s failures=%d", email, ip, n)
    return n


async def clear_login_attempts(redis, email: str, ip: str) -> None:
    """Reset the counters on a successful login."""
    fail_key, lock_key = _keys(email, ip)
    await redis.delete(fail_key, lock_key)


def client_ip(request) -> str:
    """First hop of X-Forwarded-For (behind Caddy/Traefik) else the peer."""
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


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
