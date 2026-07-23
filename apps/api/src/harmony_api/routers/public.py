"""Unauthenticated endpoints: tenant theme resolution for the web shell."""

from fastapi import APIRouter, Request
from sqlalchemy import select

from harmony_core.models import DEFAULT_TENANT_ID, Tenant, TenantSettings

router = APIRouter(prefix="/public", tags=["public"])

from harmony_core.flags import effective as effective_flags

FALLBACK = {
    "brand_name": "Harmony Capital",
    "theme_tokens": {},
    "logo_light_url": None,
    "logo_dark_url": None,
    "feature_flags": effective_flags({}),
}


@router.get("/theme")
async def theme(request: Request, host: str | None = None):
    """Resolve branding by custom domain, else the default tenant.

    The web root layout calls this per request (no-store) and injects the
    tokens as CSS variables — the white-label mechanism (docs/04 §4.4).
    """
    async with request.app.state.db() as session:
        tenant = None
        if host:
            tenant = (
                await session.execute(
                    select(Tenant).where(Tenant.custom_domain == host.split(":")[0])
                )
            ).scalar_one_or_none()
        if tenant is None:
            tenant = await session.get(Tenant, DEFAULT_TENANT_ID)
        if tenant is None:
            return FALLBACK
        settings = await session.get(TenantSettings, tenant.id)
        if settings is None:
            return {**FALLBACK, "brand_name": tenant.name}
    return {
        "brand_name": settings.brand_name,
        "theme_tokens": settings.theme_tokens,
        "logo_light_url": settings.logo_light_url,
        "logo_dark_url": settings.logo_dark_url,
        "feature_flags": effective_flags(settings.feature_flags),
    }
