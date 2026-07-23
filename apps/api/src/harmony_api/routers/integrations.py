"""PS-A: the Integrations & Key Registry API (admin-gated).

- GET  /admin/integrations           — catalog merged with stored status
- PUT  /admin/integrations/{slug}    — save (encrypt → PG → publish to redis)
- DELETE /admin/integrations/{slug}  — clear (env fallback resumes)
- POST /admin/integrations/{slug}/test      — real verification call
- POST /admin/integrations/{slug}/generate  — for generate-able entries
- GET  /admin/integrations/status    — wizard summary (N of M required ready)

`sync_integrations_to_redis` runs at API startup so a restarted redis is
repopulated from PG (PG is the source of truth; redis holds ciphertext only).
"""

import base64
import os
import secrets as pysecrets

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from harmony_core.integrations import CATALOG, catalog_by_slug, publish, resolve
from harmony_core.models import Integration, utcnow
from harmony_core.secrets import encrypt_secret

from ..deps import Auth, TenantSession, require_role

router = APIRouter(
    prefix="/admin/integrations",
    tags=["integrations"],
    dependencies=[require_role("admin", "super_admin")],
)


async def sync_integrations_to_redis(db_factory, redis) -> None:
    """API startup: PG → redis (ciphertext), so saved keys survive redis loss."""
    async with db_factory() as session:
        rows = (await session.execute(select(Integration))).scalars().all()
    for row in rows:
        await publish(redis, row.slug, row.encrypted_value)


def _entry_or_404(slug: str) -> dict:
    entry = catalog_by_slug().get(slug)
    if entry is None:
        raise HTTPException(404, f"unknown integration '{slug}'")
    return entry


@router.get("")
async def list_integrations(request: Request, session: TenantSession):
    stored = {
        r.slug: r for r in (await session.execute(select(Integration))).scalars()
    }
    out = []
    for entry in CATALOG:
        row = stored.get(entry["slug"])
        env_set = bool(os.environ.get(entry["env_var"] or ""))
        out.append({
            **{k: v for k, v in entry.items()},
            "configured": row is not None or env_set,
            "source": "registry" if row is not None else ("env" if env_set else None),
            "value_last4": row.value_last4 if row else None,
            "verified_at": row.verified_at.isoformat() if row and row.verified_at else None,
            "verify_error": row.verify_error if row else None,
        })
    return {"items": out}


@router.get("/status")
async def wizard_status(request: Request, session: TenantSession):
    """The setup-wizard summary: how many required entries are ready."""
    stored = {
        r.slug for r in (await session.execute(select(Integration))).scalars()
    }
    required = [e for e in CATALOG if e["required_level"] == "required"]
    ready = [
        e["slug"] for e in required
        if e["slug"] in stored or os.environ.get(e["env_var"] or "")
    ]
    return {
        "required_total": len(required),
        "required_ready": len(ready),
        "missing": [e["slug"] for e in required if e["slug"] not in ready],
        "green": len(ready) == len(required),
    }


class SaveIn(BaseModel):
    value: str = Field(min_length=1, max_length=500)


@router.put("/{slug}")
async def save_integration(slug: str, body: SaveIn, request: Request,
                           session: TenantSession):
    entry = _entry_or_404(slug)
    if entry.get("pointer"):
        raise HTTPException(422, f"managed elsewhere: {entry['pointer']}")
    row = await session.get(Integration, slug)
    encrypted = encrypt_secret(body.value)
    if row is None:
        row = Integration(slug=slug, encrypted_value=encrypted)
        session.add(row)
    else:
        row.encrypted_value = encrypted
    row.value_last4 = body.value[-4:]
    row.verified_at = None
    row.verify_error = None
    row.updated_at = utcnow()
    await session.flush()
    await publish(request.app.state.redis, slug, encrypted)
    return {"slug": slug, "configured": True, "source": "registry",
            "value_last4": row.value_last4,
            "hot_reload": entry.get("hot_reload", False),
            "reload_note": entry.get("reload_note")}


@router.delete("/{slug}", status_code=204)
async def clear_integration(slug: str, request: Request, session: TenantSession):
    _entry_or_404(slug)
    row = await session.get(Integration, slug)
    if row is not None:
        await session.delete(row)
    await publish(request.app.state.redis, slug, None)


@router.post("/{slug}/generate")
async def generate_integration(slug: str, request: Request,
                               session: TenantSession):
    """Generate-able entries: internal tokens and the VAPID keypair."""
    entry = _entry_or_404(slug)
    if not entry.get("generate"):
        raise HTTPException(422, "this integration is not generate-able")
    if slug == "vapid":
        try:
            from py_vapid import Vapid02
            vapid = Vapid02()
            vapid.generate_keys()
            import binascii
            from cryptography.hazmat.primitives import serialization

            raw_pub = vapid.public_key.public_bytes(
                serialization.Encoding.X962,
                serialization.PublicFormat.UncompressedPoint,
            )
            raw_priv = vapid.private_key.private_numbers().private_value.to_bytes(32, "big")
            public = base64.urlsafe_b64encode(raw_pub).rstrip(b"=").decode()
            private = base64.urlsafe_b64encode(raw_priv).rstrip(b"=").decode()
        except ImportError:
            raise HTTPException(
                501, "py-vapid not installed in the api image — generate with "
                     "`npx web-push generate-vapid-keys` and paste into .env",
            ) from None
        return {"public_key": public, "private_key": private,
                "note": "set VAPID_PUBLIC_KEY / VAPID_PRIVATE_KEY in .env and "
                        "restart api + worker (push keys are start-time env)"}
    # internal bearer tokens
    token = pysecrets.token_urlsafe(32)
    return {"token": token,
            "note": f"set {entry['env_var']} in .env for every consumer listed, "
                    f"then restart: {entry.get('reload_note', 'the consumers')}"}


# ── per-provider verification calls (cheapest possible real check) ───────


async def _test_alpha_vantage(value: str) -> str | None:
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get("https://www.alphavantage.co/query",
                             params={"function": "GLOBAL_QUOTE", "symbol": "AAPL",
                                     "apikey": value})
        body = r.json()
        if "Global Quote" in body and body["Global Quote"]:
            return None
        return str(body.get("Note") or body.get("Information")
                   or body.get("Error Message") or "unrecognized response")[:200]


async def _test_twelvedata(value: str) -> str | None:
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get("https://api.twelvedata.com/api_usage",
                             params={"apikey": value})
        body = r.json()
        if body.get("status") == "error" or "message" in body and "code" in body:
            return str(body.get("message", "invalid key"))[:200]
        return None


async def _test_fred(value: str) -> str | None:
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get(
            "https://api.stlouisfed.org/fred/series",
            params={"series_id": "DGS10", "api_key": value, "file_type": "json"})
        if r.status_code == 200:
            return None
        return f"HTTP {r.status_code}: {r.text[:150]}"


async def _test_anthropic(value: str) -> str | None:
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get("https://api.anthropic.com/v1/models",
                             headers={"x-api-key": value,
                                      "anthropic-version": "2023-06-01"})
        return None if r.status_code == 200 else f"HTTP {r.status_code}: {r.text[:150]}"


async def _test_openai(value: str) -> str | None:
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get("https://api.openai.com/v1/models",
                             headers={"Authorization": f"Bearer {value}"})
        return None if r.status_code == 200 else f"HTTP {r.status_code}: {r.text[:150]}"


async def _test_resend(value: str) -> str | None:
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get("https://api.resend.com/domains",
                             headers={"Authorization": f"Bearer {value}"})
        return None if r.status_code == 200 else f"HTTP {r.status_code}: {r.text[:150]}"


async def _test_vt_health(_value: str) -> str | None:
    base = os.environ.get("VIBETRADING_URL", "http://vibetrading:8000")
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(f"{base}/health")
        return None if r.status_code == 200 else f"sidecar HTTP {r.status_code}"


def _test_vapid_local(value: str) -> str | None:
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        return None if len(raw) == 65 and raw[0] == 4 else \
            "not an uncompressed P-256 public key (65 bytes, 0x04 prefix)"
    except Exception:  # noqa: BLE001
        return "not valid urlsafe base64"


_TESTS = {
    "alpha_vantage": _test_alpha_vantage,
    "twelvedata": _test_twelvedata,
    "fred": _test_fred,
    "anthropic": _test_anthropic,
    "openai": _test_openai,
    "resend": _test_resend,
    "vt_health": _test_vt_health,
}


@router.post("/{slug}/test")
async def test_integration(slug: str, request: Request, session: TenantSession):
    entry = _entry_or_404(slug)
    test_kind = entry.get("test")
    if not test_kind:
        raise HTTPException(422, "no verification method for this integration")
    value = await resolve(request.app.state.redis, slug, entry.get("env_var"))
    if not value:
        raise HTTPException(422, "no value configured (registry or env)")

    if test_kind == "vapid_local":
        error = _test_vapid_local(os.environ.get("VAPID_PUBLIC_KEY", value))
    else:
        try:
            error = await _TESTS[test_kind](value)
        except httpx.HTTPError as exc:
            error = f"network error: {type(exc).__name__}"

    row = await session.get(Integration, slug)
    if row is not None:
        row.verified_at = utcnow() if error is None else None
        row.verify_error = error
    return {"slug": slug, "ok": error is None, "error": error}
