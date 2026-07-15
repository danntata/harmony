"""Request dependencies: auth, tenant-scoped DB sessions, rate limits.

Every tenant-data query runs through tenant_session(), which sets the
app.tenant_id GUC inside the request transaction — the RLS policies
(infra/migrations 0001) then enforce isolation at the database, so a missing
WHERE clause can't leak across tenants.
"""

from collections.abc import AsyncIterator
from typing import Annotated

import jwt as pyjwt
from fastapi import Depends, HTTPException, Query, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .auth import AuthContext, decode_token


async def get_auth(
    request: Request,
    access_token: Annotated[str | None, Query()] = None,
) -> AuthContext:
    """Bearer header auth; `?access_token=` fallback exists for EventSource,
    which cannot set request headers. Tokens of deleted accounts are revoked
    via a Redis denylist (GDPR deletion outlives stateless JWTs)."""
    token: str | None = None
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        token = header[7:]
    elif access_token:
        token = access_token
    if not token:
        raise HTTPException(401, "authentication required")
    try:
        ctx = decode_token(token)
    except pyjwt.PyJWTError:
        raise HTTPException(401, "invalid or expired token") from None
    if await request.app.state.redis.exists(f"revoked:{ctx.user_id}"):
        raise HTTPException(401, "account no longer exists")
    return ctx


Auth = Annotated[AuthContext, Depends(get_auth)]


async def tenant_session(request: Request, auth: Auth) -> AsyncIterator[AsyncSession]:
    """Session with app.tenant_id set for RLS; commits on clean exit."""
    async with request.app.state.db() as session:
        async with session.begin():
            await session.execute(
                text("SELECT set_config('app.tenant_id', :tid, true)"),
                {"tid": str(auth.tenant_id)},
            )
            yield session


TenantSession = Annotated[AsyncSession, Depends(tenant_session)]


def require_role(*roles: str):
    def check(auth: Auth) -> AuthContext:
        if auth.role not in roles:
            raise HTTPException(403, "insufficient role")
        return auth

    return Depends(check)
