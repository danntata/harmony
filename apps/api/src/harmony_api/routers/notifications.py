import json
import os
import uuid

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select, update

from harmony_core.models import (
    CHANNELS,
    NOTIF_TYPES,
    Notification,
    NotificationPreference,
    NotificationSettings,
    PushSubscription,
)

from ..deps import Auth, TenantSession
from ..sse import HEARTBEAT_SECONDS

router = APIRouter(tags=["notifications"])


# ── feed ────────────────────────────────────────────────────────────────


@router.get("/notifications")
async def list_notifications(auth: Auth, session: TenantSession, limit: int = 30):
    rows = (
        (
            await session.execute(
                select(Notification)
                .where(Notification.user_id == auth.user_id)
                .order_by(Notification.created_at.desc())
                .limit(min(limit, 100))
            )
        )
        .scalars()
        .all()
    )
    unread = (
        await session.execute(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == auth.user_id, Notification.read_at.is_(None))
        )
    ).scalar_one()
    return {
        "unread": unread,
        "items": [
            {
                "id": str(n.id),
                "notif_type": n.notif_type,
                "title": n.title,
                "body": n.body,
                "data": n.data,
                "read": n.read_at is not None,
                "created_at": n.created_at.isoformat(),
            }
            for n in rows
        ],
    }


class MarkRead(BaseModel):
    ids: list[uuid.UUID] | None = None  # None = all


@router.post("/notifications/read", status_code=204)
async def mark_read(body: MarkRead, auth: Auth, session: TenantSession):
    stmt = (
        update(Notification)
        .where(Notification.user_id == auth.user_id, Notification.read_at.is_(None))
        .values(read_at=func.now())
    )
    if body.ids:
        stmt = stmt.where(Notification.id.in_(body.ids))
    await session.execute(stmt)


@router.get("/notifications/stream")
async def notifications_stream(request: Request, auth: Auth):
    """Live user-scoped channel; the feed itself comes from the table."""

    async def gen():
        pubsub = request.app.state.redis.pubsub()
        await pubsub.subscribe(f"user:{auth.user_id}:notifications")
        try:
            while True:
                msg = await pubsub.get_message(
                    ignore_subscribe_messages=True, timeout=HEARTBEAT_SECONDS
                )
                if msg is None:
                    yield ": ping\n\n"
                    continue
                yield f"event: notification\ndata: {msg['data']}\n\n"
        finally:
            await pubsub.unsubscribe()
            await pubsub.aclose()

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ── preferences ─────────────────────────────────────────────────────────


class PrefUpdate(BaseModel):
    notif_type: str
    channel: str
    enabled: bool


class SettingsUpdate(BaseModel):
    quiet_hours_start: int | None = None
    quiet_hours_end: int | None = None
    max_per_day: int | None = None


@router.get("/notification-preferences")
async def get_preferences(auth: Auth, session: TenantSession):
    rows = (
        (
            await session.execute(
                select(NotificationPreference).where(
                    NotificationPreference.user_id == auth.user_id
                )
            )
        )
        .scalars()
        .all()
    )
    overrides = {(r.notif_type, r.channel): r.enabled for r in rows}
    settings = await session.get(NotificationSettings, auth.user_id)
    return {
        "matrix": [
            {
                "notif_type": t,
                "channel": c,
                "enabled": overrides.get((t, c), True),
            }
            for t in NOTIF_TYPES
            for c in CHANNELS
        ],
        "settings": {
            "quiet_hours_start": settings.quiet_hours_start if settings else None,
            "quiet_hours_end": settings.quiet_hours_end if settings else None,
            "max_per_day": settings.max_per_day if settings else 20,
        },
    }


@router.put("/notification-preferences", status_code=204)
async def set_preference(body: PrefUpdate, auth: Auth, session: TenantSession):
    if body.notif_type not in NOTIF_TYPES or body.channel not in CHANNELS:
        from fastapi import HTTPException

        raise HTTPException(422, "unknown notif_type or channel")
    row = await session.get(
        NotificationPreference, (auth.user_id, body.notif_type, body.channel)
    )
    if row:
        row.enabled = body.enabled
    else:
        session.add(
            NotificationPreference(
                user_id=auth.user_id,
                notif_type=body.notif_type,
                channel=body.channel,
                enabled=body.enabled,
            )
        )


@router.put("/notification-settings", status_code=204)
async def set_settings(body: SettingsUpdate, auth: Auth, session: TenantSession):
    row = await session.get(NotificationSettings, auth.user_id)
    if row is None:
        row = NotificationSettings(user_id=auth.user_id)
        session.add(row)
    if body.quiet_hours_start is not None or body.quiet_hours_end is not None:
        row.quiet_hours_start = body.quiet_hours_start
        row.quiet_hours_end = body.quiet_hours_end
    if body.max_per_day is not None:
        row.max_per_day = max(1, min(200, body.max_per_day))


# ── web push ────────────────────────────────────────────────────────────


class PushSub(BaseModel):
    endpoint: str
    keys: dict  # {p256dh, auth}


@router.get("/push/vapid-public-key")
async def vapid_public_key(_auth: Auth):
    # The key is public by nature, but policy is authz on every endpoint —
    # only signed-in users ever subscribe (caught by the Phase 12 authz sweep).
    return {"key": os.environ.get("VAPID_PUBLIC_KEY", "")}


@router.post("/push/subscriptions", status_code=201)
async def subscribe(body: PushSub, auth: Auth, session: TenantSession):
    existing = (
        await session.execute(
            select(PushSubscription).where(PushSubscription.endpoint == body.endpoint)
        )
    ).scalar_one_or_none()
    if existing is None:
        session.add(
            PushSubscription(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                endpoint=body.endpoint,
                p256dh=body.keys.get("p256dh", ""),
                auth=body.keys.get("auth", ""),
            )
        )
    return {"ok": True}


class Unsubscribe(BaseModel):
    endpoint: str


@router.post("/push/unsubscribe", status_code=204)
async def unsubscribe(body: Unsubscribe, auth: Auth, session: TenantSession):
    from sqlalchemy import delete

    await session.execute(
        delete(PushSubscription).where(
            PushSubscription.endpoint == body.endpoint,
            PushSubscription.user_id == auth.user_id,
        )
    )
