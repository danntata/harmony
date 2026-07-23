"""PS-D: saved filter presets — named per-user filters, pinnable, alertable.

The preset stores the URL query string (the filter state IS the URL), so a
preset survives logout and renders identically from its shared link. `alert`
opts a preset into notify-on-new-match (evaluated by the worker when a signal
is created).
"""

import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from harmony_core.models import FilterPreset

from ..deps import Auth, TenantSession

router = APIRouter(tags=["presets"])


class PresetIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    query: str = Field(default="", max_length=2000)
    entity: str = Field(default="signals", max_length=20)
    pinned: bool = False
    alert: bool = False


class PresetPatch(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    query: str | None = Field(default=None, max_length=2000)
    pinned: bool | None = None
    alert: bool | None = None


def _serialize(p: FilterPreset) -> dict:
    return {
        "id": str(p.id),
        "name": p.name,
        "entity": p.entity,
        "query": p.query,
        "pinned": p.pinned,
        "alert": p.alert,
        "created_at": p.created_at.isoformat(),
    }


@router.get("/presets")
async def list_presets(session: TenantSession, auth: Auth, entity: str | None = None):
    q = select(FilterPreset).where(FilterPreset.user_id == auth.user_id)
    if entity:
        q = q.where(FilterPreset.entity == entity)
    q = q.order_by(FilterPreset.pinned.desc(), FilterPreset.created_at.desc())
    rows = (await session.execute(q)).scalars().all()
    return {"items": [_serialize(p) for p in rows]}


@router.post("/presets", status_code=201)
async def create_preset(body: PresetIn, session: TenantSession, auth: Auth):
    preset = FilterPreset(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        name=body.name.strip(),
        entity=body.entity,
        query=body.query.lstrip("?"),
        pinned=body.pinned,
        alert=body.alert,
    )
    session.add(preset)
    await session.flush()
    return _serialize(preset)


async def _owned(session, auth, preset_id: uuid.UUID) -> FilterPreset:
    p = await session.get(FilterPreset, preset_id)
    if p is None or p.user_id != auth.user_id:
        raise HTTPException(404, "preset not found")
    return p


@router.patch("/presets/{preset_id}")
async def update_preset(
    preset_id: uuid.UUID, body: PresetPatch, session: TenantSession, auth: Auth
):
    p = await _owned(session, auth, preset_id)
    if body.name is not None:
        p.name = body.name.strip()
    if body.query is not None:
        p.query = body.query.lstrip("?")
    if body.pinned is not None:
        p.pinned = body.pinned
    if body.alert is not None:
        p.alert = body.alert
    await session.flush()
    return _serialize(p)


@router.delete("/presets/{preset_id}", status_code=204)
async def delete_preset(preset_id: uuid.UUID, session: TenantSession, auth: Auth):
    p = await _owned(session, auth, preset_id)
    await session.delete(p)
