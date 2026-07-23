"""Slim multi-channel notification dispatcher (docs/10 §10.1).

Channel routing: in-app always (it's the feed), push + email honor per-user
preferences, quiet hours (user-local, non-urgent types), and a daily cap.
Email: SMTP by default (MailHog in dev compose) or Resend when RESEND_API_KEY
is set — one interface, no external account required to develop.
"""

import asyncio
import json
import logging
import os
import smtplib
import uuid
from datetime import datetime, timezone
from email.mime.text import MIMEText
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import delete, func, select

from harmony_core.models import (
    Notification,
    NotificationPreference,
    NotificationSettings,
    NotificationTemplate,
    PushSubscription,
    TenantSettings,
    User,
)


class _SafeVars(dict):
    """format_map that leaves unknown {vars} literal instead of raising."""

    def __missing__(self, key: str) -> str:
        return "{" + key + "}"

log = logging.getLogger("harmony.notify")

# Quiet-hours exempt (docs/10 §10.3). "execution" joined with VT-C: a fill or
# stop-loss on the demo account is the pipeline's terminal, highest-priority
# event — it must never be suppressed by quiet hours or the daily cap.
URGENT_TYPES = {"analysis_failed", "price_alert", "execution"}


def _user_channel(user_id) -> str:
    return f"user:{user_id}:notifications"


async def _enabled(session, user_id, notif_type: str, channel: str) -> bool:
    from harmony_core.models import OPT_IN_NOTIF_TYPES

    row = await session.get(NotificationPreference, (user_id, notif_type, channel))
    if row is not None:
        return row.enabled
    return notif_type not in OPT_IN_NOTIF_TYPES  # digest is opt-in


def _in_quiet_hours(settings: NotificationSettings | None, tz_name: str) -> bool:
    if not settings or settings.quiet_hours_start is None or settings.quiet_hours_end is None:
        return False
    try:
        hour = datetime.now(ZoneInfo(tz_name or "UTC")).hour
    except Exception:  # noqa: BLE001 — bad tz string must not kill dispatch
        hour = datetime.now(timezone.utc).hour
    start, end = settings.quiet_hours_start, settings.quiet_hours_end
    if start == end:
        return False
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end  # window crosses midnight


async def _send_email(to: str, subject: str, body_html: str, from_name: str,
                      redis=None) -> None:
    # registry value (admin-saved, hot-reload) wins over env (PS-A)
    resend_key = None
    if redis is not None:
        from harmony_core.integrations import resolve as _resolve_key

        resend_key = await _resolve_key(redis, "resend")
    resend_key = resend_key or os.environ.get("RESEND_API_KEY")
    sender = os.environ.get("EMAIL_FROM", "research@harmonycapital.dev")
    if resend_key:
        async with httpx.AsyncClient(timeout=15) as client:
            await client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {resend_key}"},
                json={
                    "from": f"{from_name} <{sender}>",
                    "to": [to],
                    "subject": subject,
                    "html": body_html,
                },
            )
        return

    def _smtp() -> None:
        msg = MIMEText(body_html, "html")
        msg["Subject"] = subject
        msg["From"] = f"{from_name} <{sender}>"
        msg["To"] = to
        with smtplib.SMTP(
            os.environ.get("SMTP_HOST", "mailhog"),
            int(os.environ.get("SMTP_PORT", "1025")),
            timeout=10,
        ) as smtp:
            if os.environ.get("SMTP_USER"):
                smtp.starttls()
                smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            smtp.send_message(msg)

    await asyncio.to_thread(_smtp)


def _email_html(brand: str, title: str, body: str, link: str) -> str:
    return f"""
<div style="font-family:Georgia,serif;max-width:540px;margin:0 auto;color:#16283f">
  <h2 style="border-bottom:2px solid #b08a3e;padding-bottom:8px">{brand}</h2>
  <h3 style="margin:16px 0 4px">{title}</h3>
  <p style="color:#4a5e74;line-height:1.5">{body}</p>
  <p><a href="{link}" style="background:#4a6b8a;color:#f7f6f1;padding:8px 18px;
     border-radius:8px;text-decoration:none;font-family:sans-serif;font-size:14px">
     Open in {brand}</a></p>
  <p style="color:#8494a6;font-size:11px;margin-top:24px">
    {brand} produces research and analysis — not investment advice.<br>
    Manage notification preferences in Settings → Notifications.
  </p>
</div>"""


async def _send_push(ctx, session, user_id, payload: dict) -> None:
    try:
        from pywebpush import WebPushException, webpush
    except ImportError:
        log.warning("pywebpush not installed; skipping push")
        return
    private_key = os.environ.get("VAPID_PRIVATE_KEY", "").replace("\\n", "\n")
    if not private_key:
        return
    subs = (
        (await session.execute(
            select(PushSubscription).where(PushSubscription.user_id == user_id)
        )).scalars().all()
    )
    claims_email = os.environ.get("VAPID_CLAIM_EMAIL", "mailto:admin@harmonycapital.dev")
    dead: list[str] = []
    for sub in subs:
        def _push(s=sub) -> None:
            webpush(
                subscription_info={
                    "endpoint": s.endpoint,
                    "keys": {"p256dh": s.p256dh, "auth": s.auth},
                },
                data=json.dumps(payload),
                vapid_private_key=private_key,
                vapid_claims={"sub": claims_email},
            )
        try:
            await asyncio.to_thread(_push)
        except WebPushException as exc:
            status = getattr(exc.response, "status_code", None)
            if status in (404, 410):
                dead.append(sub.endpoint)  # subscription expired — prune
            else:
                log.warning("push failed for %s: %s", sub.endpoint[:40], exc)
    if dead:
        await session.execute(
            delete(PushSubscription).where(PushSubscription.endpoint.in_(dead))
        )


async def dispatch(
    ctx,
    tenant_session_factory,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    notif_type: str,
    title: str,
    body: str,
    data: dict,
    template_vars: dict | None = None,
) -> None:
    """Route one notification through all channels. Never raises."""
    try:
        async with tenant_session_factory(ctx, tenant_id) as session:
            user = await session.get(User, user_id)
            if user is None:
                return
            settings = await session.get(NotificationSettings, user_id)
            tenant_settings = await session.get(TenantSettings, tenant_id)
            brand = tenant_settings.brand_name if tenant_settings else "Harmony Capital"

            # Tenant template override (admin panel); default copy otherwise.
            template = await session.get(
                NotificationTemplate, (tenant_id, notif_type)
            )
            if template:
                tvars = _SafeVars(brand_name=brand, **(template_vars or {}))
                title = template.title_tmpl.format_map(tvars)
                body = template.body_tmpl.format_map(tvars)

            # Daily cap (Redis, resets with key TTL)
            cap_key = f"notifcap:{user_id}"
            count = await ctx["redis"].incr(cap_key)
            if count == 1:
                await ctx["redis"].expire(cap_key, 86_400)
            if (count > (settings.max_per_day if settings else 20)
                    and notif_type not in URGENT_TYPES):
                log.info("daily notification cap hit for user %s", user_id)
                return

            # 1 · in-app (always)
            notification = Notification(
                tenant_id=tenant_id,
                user_id=user_id,
                notif_type=notif_type,
                title=title,
                body=body,
                data=data,
            )
            session.add(notification)
            await session.flush()
            await ctx["redis"].publish(
                _user_channel(user_id),
                json.dumps(
                    {
                        "id": str(notification.id),
                        "notif_type": notif_type,
                        "title": title,
                        "body": body,
                        "data": data,
                    }
                ),
            )

            quiet = notif_type not in URGENT_TYPES and _in_quiet_hours(
                settings, user.timezone
            )
            base_url = os.environ.get("PUBLIC_WEB_URL", "http://localhost:3000")
            link = f"{base_url}{data.get('path', '/')}"

            # 2 · push
            if not quiet and await _enabled(session, user_id, notif_type, "push"):
                await _send_push(
                    ctx, session, user_id,
                    {"title": title, "body": body, "path": data.get("path", "/")},
                )

            # 3 · email
            if not quiet and await _enabled(session, user_id, notif_type, "email"):
                try:
                    await _send_email(
                        user.email, f"{title}", _email_html(brand, title, body, link), brand,
                        redis=ctx.get("redis"),
                    )
                except Exception:  # noqa: BLE001
                    log.exception("email send failed for %s", user.email)

            await session.commit()
    except Exception:  # noqa: BLE001 — notifications must never fail the run
        log.exception("dispatch failed (%s for user %s)", notif_type, user_id)
