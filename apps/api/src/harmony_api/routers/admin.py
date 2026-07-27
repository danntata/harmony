import os
import re
import uuid
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from harmony_core.models import (
    NOTIF_TYPES,
    ROLES,
    Analysis,
    AnalysisEvent,
    AuditLog,
    Membership,
    NotificationTemplate,
    SignalValidation,
    TenantLLMConfig,
    TenantProviderKey,
    TenantSettings,
    User,
)

from ..crypto import encrypt_secret
from ..deps import Auth, TenantSession, require_role

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[require_role("admin", "super_admin")],
)

KNOWN_PROVIDERS = ("anthropic", "openai", "google", "deepseek", "openrouter",
                   "ollama", "alpha_vantage", "polygon", "finnhub")
KNOWN_LLM_PROVIDERS = ("anthropic", "openai", "google", "deepseek",
                       "openrouter", "ollama")


async def _audit(session, auth, action: str, target: dict) -> None:
    session.add(
        AuditLog(
            tenant_id=auth.tenant_id,
            actor_user_id=auth.user_id,
            action=action,
            target=target,
        )
    )


# ── branding ────────────────────────────────────────────────────────────

# A theme token value is a COLOUR, nothing else. The shell renders these into
# a <style> block, so anything that is not a colour is CSS injection: this
# endpoint used to accept `red;}body{display:none` (22 chars, starts after a
# `--` key) and the shell wrote it through verbatim. Admin-only, so not a
# privilege boundary — but an admin could hide the legal disclaimer or overlay
# the page, and neither should be reachable through a branding field.
# The web shell applies the same rule again in lib/brand.ts.
_COLOR = re.compile(
    r"#[0-9a-fA-F]{3,8}"
    r"|rgba?\([\d\s.,%/]+\)"
    r"|hsla?\([\d\s.,%/]+\)"
    r"|[a-zA-Z]{3,20}"  # named colours
)


class BrandingIn(BaseModel):
    brand_name: str = Field(min_length=1, max_length=120)
    theme_tokens: dict[str, str] = Field(default_factory=dict)
    logo_light_url: str | None = None
    logo_dark_url: str | None = None
    retention_days: int | None = Field(default=None, ge=7, le=3650)


@router.get("/branding")
async def get_branding(auth: Auth, session: TenantSession):
    settings = await session.get(TenantSettings, auth.tenant_id)
    if settings is None:
        raise HTTPException(404, "tenant settings missing — run the seed script")
    return {
        "brand_name": settings.brand_name,
        "theme_tokens": settings.theme_tokens,
        "logo_light_url": settings.logo_light_url,
        "logo_dark_url": settings.logo_dark_url,
        "retention_days": settings.retention_days,
    }


@router.put("/branding")
async def put_branding(body: BrandingIn, auth: Auth, session: TenantSession):
    tokens = {
        k: v.strip() for k, v in body.theme_tokens.items()
        if k.startswith("--") and len(v) < 60 and _COLOR.fullmatch(v.strip())
    }
    settings = await session.get(TenantSettings, auth.tenant_id)
    if settings is None:
        settings = TenantSettings(tenant_id=auth.tenant_id, brand_name=body.brand_name)
        session.add(settings)
    settings.brand_name = body.brand_name
    settings.theme_tokens = tokens
    settings.logo_light_url = body.logo_light_url
    settings.logo_dark_url = body.logo_dark_url
    settings.retention_days = body.retention_days
    await _audit(session, auth, "branding.updated",
                 {"brand_name": body.brand_name, "tokens": list(tokens),
                  "retention_days": body.retention_days})
    return {"ok": True}


# ── users & roles ───────────────────────────────────────────────────────


@router.get("/users")
async def list_users(auth: Auth, session: TenantSession):
    rows = (
        await session.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(Membership.tenant_id == auth.tenant_id)
            .order_by(User.created_at)
        )
    ).all()
    return {
        "items": [
            {
                "user_id": str(u.id),
                "email": u.email,
                "display_name": u.display_name,
                "role": m.role,
                "is_active": u.is_active,
                "created_at": u.created_at.isoformat(),
            }
            for m, u in rows
        ]
    }


class RoleUpdate(BaseModel):
    role: str


@router.put("/users/{user_id}/role")
async def set_role(user_id: uuid.UUID, body: RoleUpdate, auth: Auth, session: TenantSession):
    if body.role not in ROLES:
        raise HTTPException(422, f"role must be one of {ROLES}")
    if user_id == auth.user_id:
        raise HTTPException(422, "you cannot change your own role")
    membership = await session.get(Membership, (auth.tenant_id, user_id))
    if membership is None:
        raise HTTPException(404, "no membership for that user in this tenant")
    old = membership.role
    membership.role = body.role
    await _audit(session, auth, "user.role_changed",
                 {"user_id": str(user_id), "from": old, "to": body.role})
    return {"ok": True}


# ── LLM engine config ───────────────────────────────────────────────────


class LLMConfigIn(BaseModel):
    llm_provider: str
    deep_think_llm: str = Field(max_length=80)
    quick_think_llm: str = Field(max_length=80)
    max_debate_rounds: int = Field(ge=1, le=3)
    monthly_spend_cap_usd: float | None = Field(default=None, ge=0)


@router.get("/llm-config")
async def get_llm_config(auth: Auth, session: TenantSession):
    cfg = await session.get(TenantLLMConfig, auth.tenant_id)
    if cfg is None:
        cfg = TenantLLMConfig(tenant_id=auth.tenant_id)  # defaults
        session.add(cfg)
        await session.flush()
    return {
        "llm_provider": cfg.llm_provider,
        "deep_think_llm": cfg.deep_think_llm,
        "quick_think_llm": cfg.quick_think_llm,
        "max_debate_rounds": cfg.max_debate_rounds,
        "monthly_spend_cap_usd": (
            float(cfg.monthly_spend_cap_usd)
            if cfg.monthly_spend_cap_usd is not None else None
        ),
        "providers": KNOWN_LLM_PROVIDERS,
    }


@router.put("/llm-config")
async def put_llm_config(body: LLMConfigIn, auth: Auth, session: TenantSession):
    if body.llm_provider not in KNOWN_LLM_PROVIDERS:
        raise HTTPException(422, f"provider must be one of {KNOWN_LLM_PROVIDERS}")
    cfg = await session.get(TenantLLMConfig, auth.tenant_id)
    if cfg is None:
        cfg = TenantLLMConfig(tenant_id=auth.tenant_id)
        session.add(cfg)
    for key in ("llm_provider", "deep_think_llm", "quick_think_llm",
                "max_debate_rounds", "monthly_spend_cap_usd"):
        setattr(cfg, key, getattr(body, key))
    await _audit(session, auth, "llm_config.updated", body.model_dump())
    return {"ok": True}


# ── provider keys (write-only, encrypted at rest) ───────────────────────


class ProviderKeyIn(BaseModel):
    provider: str
    key: str = Field(min_length=4, max_length=500)


@router.get("/provider-keys")
async def list_provider_keys(auth: Auth, session: TenantSession):
    rows = (
        (await session.execute(
            select(TenantProviderKey).order_by(TenantProviderKey.provider)
        )).scalars().all()
    )
    return {
        "items": [
            {
                "provider": r.provider,
                "key_last4": r.key_last4,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.put("/provider-keys")
async def put_provider_key(body: ProviderKeyIn, auth: Auth, session: TenantSession):
    if body.provider not in KNOWN_PROVIDERS:
        raise HTTPException(422, f"provider must be one of {KNOWN_PROVIDERS}")
    existing = (
        await session.execute(
            select(TenantProviderKey).where(TenantProviderKey.provider == body.provider)
        )
    ).scalar_one_or_none()
    encrypted = encrypt_secret(body.key)
    if existing:
        existing.encrypted_key = encrypted
        existing.key_last4 = body.key[-4:]
    else:
        session.add(
            TenantProviderKey(
                tenant_id=auth.tenant_id,
                provider=body.provider,
                encrypted_key=encrypted,
                key_last4=body.key[-4:],
            )
        )
    await _audit(session, auth, "provider_key.set", {"provider": body.provider})
    return {"ok": True, "key_last4": body.key[-4:]}


@router.delete("/provider-keys/{provider}", status_code=204)
async def delete_provider_key(provider: str, auth: Auth, session: TenantSession):
    row = (
        await session.execute(
            select(TenantProviderKey).where(TenantProviderKey.provider == provider)
        )
    ).scalar_one_or_none()
    if row:
        await session.delete(row)
        await _audit(session, auth, "provider_key.deleted", {"provider": provider})


# ── notification templates ─────────────────────────────────────────────

TEMPLATE_VARS = {"ticker", "rating", "action", "confidence", "brand_name"}


class TemplateIn(BaseModel):
    notif_type: str
    title_tmpl: str = Field(max_length=300)
    body_tmpl: str = Field(max_length=2000)


def _validate_template(tmpl: str) -> None:
    import string

    for _, field, _, _ in string.Formatter().parse(tmpl):
        if field is not None and field not in TEMPLATE_VARS:
            raise HTTPException(
                422,
                f"unknown template variable {{{field}}} — allowed: "
                + ", ".join(sorted(TEMPLATE_VARS)),
            )


@router.get("/templates")
async def list_templates(auth: Auth, session: TenantSession):
    rows = (
        (await session.execute(select(NotificationTemplate))).scalars().all()
    )
    overrides = {r.notif_type: r for r in rows}
    return {
        "items": [
            {
                "notif_type": t,
                "title_tmpl": overrides[t].title_tmpl if t in overrides else None,
                "body_tmpl": overrides[t].body_tmpl if t in overrides else None,
                "customized": t in overrides,
            }
            for t in NOTIF_TYPES
        ],
        "variables": sorted(TEMPLATE_VARS),
    }


@router.put("/templates")
async def put_template(body: TemplateIn, auth: Auth, session: TenantSession):
    if body.notif_type not in NOTIF_TYPES:
        raise HTTPException(422, f"notif_type must be one of {NOTIF_TYPES}")
    _validate_template(body.title_tmpl)
    _validate_template(body.body_tmpl)
    row = await session.get(NotificationTemplate, (auth.tenant_id, body.notif_type))
    if row:
        row.title_tmpl, row.body_tmpl = body.title_tmpl, body.body_tmpl
        row.updated_by = auth.user_id
    else:
        session.add(
            NotificationTemplate(
                tenant_id=auth.tenant_id,
                notif_type=body.notif_type,
                title_tmpl=body.title_tmpl,
                body_tmpl=body.body_tmpl,
                updated_by=auth.user_id,
            )
        )
    await _audit(session, auth, "template.updated", {"notif_type": body.notif_type})
    return {"ok": True}


@router.delete("/templates/{notif_type}", status_code=204)
async def reset_template(notif_type: str, auth: Auth, session: TenantSession):
    row = await session.get(NotificationTemplate, (auth.tenant_id, notif_type))
    if row:
        await session.delete(row)
        await _audit(session, auth, "template.reset", {"notif_type": notif_type})


# ── signals: on-demand lifecycle evaluation ─────────────────────────────


@router.post("/signals/evaluate", status_code=202)
async def evaluate_signals_now(request: Request, auth: Auth, session: TenantSession):
    """Enqueue the price-alert engine immediately (cron runs it every 10 min)."""
    await request.app.state.arq.enqueue_job("evaluate_all_signals")
    await _audit(session, auth, "signals.evaluated", {})
    return {"queued": True}


@router.post("/paper/evaluate", status_code=202)
async def evaluate_paper_now(request: Request, auth: Auth, session: TenantSession):
    """Enqueue the demo-portfolio lifecycle pass immediately (cron: 10 min)."""
    await request.app.state.arq.enqueue_job("evaluate_paper_trading")
    await _audit(session, auth, "paper.evaluated", {})
    return {"queued": True}


@router.post("/digest/send", status_code=202)
async def send_digest_now(request: Request, auth: Auth, session: TenantSession):
    """Send the daily brief immediately (cron runs it 11:00 UTC)."""
    await request.app.state.arq.enqueue_job("send_daily_digest")
    await _audit(session, auth, "digest.sent", {})
    return {"queued": True}


# ── usage (basic until Phase 7 lands) ───────────────────────────────────


@router.get("/usage")
async def usage(auth: Auth, session: TenantSession):
    since = date.today() - timedelta(days=30)
    per_day = (
        await session.execute(
            select(
                func.date_trunc("day", Analysis.created_at).label("day"),
                func.count().label("runs"),
            )
            .where(Analysis.created_at >= since)
            .group_by("day")
            .order_by("day")
        )
    ).all()
    by_status = (
        await session.execute(
            select(Analysis.status, func.count()).group_by(Analysis.status)
        )
    ).all()
    total_cost = (
        await session.execute(
            select(
                func.coalesce(
                    func.sum(
                        AnalysisEvent.payload["total_cost_usd"].as_float()
                    ),
                    0.0,
                )
            ).where(
                AnalysisEvent.event_type == "analysis.completed",
                AnalysisEvent.created_at >= since,
            )
        )
    ).scalar_one()
    return {
        "per_day": [
            {"day": d.date().isoformat(), "runs": runs} for d, runs in per_day
        ],
        "by_status": dict(by_status),
        "cost_usd_30d": round(float(total_cost), 2),
    }


# ── audit log ───────────────────────────────────────────────────────────


class ExecutionConfigIn(BaseModel):
    broker: str = Field(pattern="^(stub|oanda_practice)$")
    account_ref: str | None = Field(default=None, max_length=80)
    api_token: str | None = Field(default=None, max_length=200)
    enabled: bool = False
    mandate: dict = Field(default_factory=dict)


@router.get("/execution-config")
async def get_execution_config(auth: Auth, session: TenantSession):
    from harmony_core.models import ExecutionConfig

    cfg = await session.get(ExecutionConfig, auth.tenant_id)
    if cfg is None:
        return {"configured": False}
    return {
        "configured": True, "broker": cfg.broker, "account_ref": cfg.account_ref,
        "token_last4": cfg.token_last4, "enabled": cfg.enabled,
        "mandate": cfg.mandate, "halted": cfg.halted,
    }


@router.put("/execution-config")
async def put_execution_config(
    body: ExecutionConfigIn, auth: Auth, session: TenantSession
):
    """Paper brokers only — the adapter guard also re-validates at call time."""
    from harmony_core.execution import LiveModeRejected, validate_broker_config
    from harmony_core.models import ExecutionConfig

    try:
        validate_broker_config(
            {"broker": body.broker, "environment": "practice",
             "account_ref": body.account_ref or ""}
        )
    except LiveModeRejected as exc:
        raise HTTPException(422, str(exc)) from None
    if body.broker == "oanda_practice" and body.enabled and not (
        body.api_token or body.account_ref
    ):
        raise HTTPException(422, "oanda_practice needs account_ref and api_token")

    cfg = await session.get(ExecutionConfig, auth.tenant_id)
    if cfg is None:
        cfg = ExecutionConfig(tenant_id=auth.tenant_id)
        session.add(cfg)
    cfg.broker = body.broker
    cfg.account_ref = body.account_ref
    cfg.enabled = body.enabled
    cfg.mandate = body.mandate
    if body.api_token:
        cfg.encrypted_token = encrypt_secret(body.api_token)
        cfg.token_last4 = body.api_token[-4:]
    await _audit(session, auth, "execution_config.updated",
                 {"broker": body.broker, "enabled": body.enabled})
    return {"ok": True}


@router.get("/validation-stats")
async def validation_stats(request: Request, auth: Auth, session: TenantSession):
    """VT-A observability: run counts, failure rate, cache hit rate, duration,
    and today's quota consumption — all tenant-scoped via RLS."""
    import os

    by_status = dict(
        (
            await session.execute(
                select(SignalValidation.status, func.count()).group_by(
                    SignalValidation.status
                )
            )
        ).all()
    )
    cache_hits = (
        await session.execute(
            select(func.count()).where(SignalValidation.cache_hit.is_(True))
        )
    ).scalar_one()
    avg_duration = (
        await session.execute(
            select(
                func.avg(
                    func.extract(
                        "epoch",
                        SignalValidation.completed_at - SignalValidation.created_at,
                    )
                )
            ).where(SignalValidation.completed_at.isnot(None))
        )
    ).scalar_one()
    total = sum(by_status.values())
    terminal = by_status.get("validated", 0) + by_status.get("unavailable", 0)
    quota = int(os.environ.get("VALIDATIONS_PER_TENANT_PER_DAY", "50"))
    used_today = await request.app.state.redis.get(
        f"vtquota:{auth.tenant_id}:{date.today().isoformat()}"
    )
    return {
        "by_status": by_status,
        "total": total,
        "failure_rate": (
            round(by_status.get("unavailable", 0) / terminal, 4) if terminal else None
        ),
        "cache_hit_rate": round(cache_hits / total, 4) if total else None,
        "avg_duration_seconds": (
            round(float(avg_duration), 1) if avg_duration is not None else None
        ),
        "quota_per_day": quota,
        "quota_used_today": int(used_today or 0),
    }


class FlagIn(BaseModel):
    flag: str = Field(min_length=1, max_length=40)
    enabled: bool


@router.get("/flags")
async def get_flags(auth: Auth, session: TenantSession):
    from harmony_core.flags import FLAG_DEFAULTS, effective
    from harmony_core.models import TenantSettings

    settings = await session.get(TenantSettings, auth.tenant_id)
    stored = settings.feature_flags if settings else {}
    return {"flags": effective(stored), "defaults": FLAG_DEFAULTS}


@router.put("/flags")
async def set_flag(body: FlagIn, auth: Auth, session: TenantSession):
    """Flip a runtime feature flag (PS-B dedupe). No deploy needed — the web
    shell reads flags from /public/theme on the next load."""
    from harmony_core.flags import FLAG_DEFAULTS
    from harmony_core.models import TenantSettings

    if body.flag not in FLAG_DEFAULTS:
        raise HTTPException(422, f"unknown flag '{body.flag}'")
    settings = await session.get(TenantSettings, auth.tenant_id)
    if settings is None:
        raise HTTPException(404, "tenant settings not found")
    flags = dict(settings.feature_flags or {})
    flags[body.flag] = body.enabled
    settings.feature_flags = flags
    await _audit(session, auth, "feature_flag.set",
                {"flag": body.flag, "enabled": body.enabled})
    return {"flag": body.flag, "enabled": body.enabled}


@router.get("/services")
async def service_health(auth: Auth):
    """Sidecar health row for the operator dashboard (FIN-A resource
    hygiene): the streamed Qt app and the validation engine run continuously
    — surface their reachability and latency."""
    import time

    import httpx

    targets = {
        "vibetrading": os.environ.get("VIBETRADING_URL", "http://vibetrading:8000") + "/health",
        "fincept": os.environ.get("FINCEPT_URL", "http://fincept:3000") + "/",
    }
    out = {}
    async with httpx.AsyncClient(timeout=5) as client:
        for name, url in targets.items():
            started = time.monotonic()
            try:
                res = await client.get(url)
                out[name] = {
                    "healthy": res.status_code < 500,
                    "status_code": res.status_code,
                    "latency_ms": int((time.monotonic() - started) * 1000),
                }
            except httpx.HTTPError as exc:
                out[name] = {"healthy": False, "error": type(exc).__name__}
    return out


@router.get("/audit-log")
async def audit_log(auth: Auth, session: TenantSession, limit: int = 100):
    rows = (
        (await session.execute(
            select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 500))
        )).scalars().all()
    )
    return {
        "items": [
            {
                "id": r.id,
                "actor_user_id": str(r.actor_user_id),
                "action": r.action,
                "target": r.target,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }
