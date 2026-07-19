"""SIH-B: strategy-first market scans.

Kick off a scan of a saved StrategySpec across a market universe; the worker
ranks every market by current fit (Tier 1 of the funnel) and writes progress +
ranked results to the row. The top matches escalate to the analysis pipeline
in SIH-C. Applicability-guarded and quota'd like the Alpha Zoo bench.
"""

import os
import uuid
from datetime import date

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from harmony_core.models import ScanRun, StrategySpec
from harmony_core.scanner import DEFAULT_SCAN_UNIVERSE, scan_applicability

from ..deps import Auth, TenantSession

router = APIRouter(prefix="/scans", tags=["scans"])

VALIDATION_QUEUE = "arq:validation"  # scans share the sidecar/heavy queue


class ScanIn(BaseModel):
    spec_id: uuid.UUID
    universe: list[str] | None = Field(default=None, max_length=200)
    top_k: int = Field(default=5, ge=1, le=20)


def _spec_dict(s: StrategySpec) -> dict:
    return {
        "key_levels": s.key_levels, "applicable_classes": s.applicable_classes,
        "applicable_sessions": s.applicable_sessions,
        "direction_bias": s.direction_bias,
    }


@router.post("", status_code=202)
async def kickoff_scan(body: ScanIn, request: Request, auth: Auth,
                       session: TenantSession):
    spec = await session.get(StrategySpec, body.spec_id)
    if spec is None or spec.user_id != auth.user_id:
        raise HTTPException(404, "strategy spec not found")

    universe = [t.upper().strip() for t in (body.universe or DEFAULT_SCAN_UNIVERSE)]
    if not universe:
        raise HTTPException(422, "scan universe is empty")

    # applicability guard: explanation, not a bad number
    denial = scan_applicability(_spec_dict(spec), universe)
    if denial:
        raise HTTPException(422, denial)

    # daily scan quota (scans are cheap, but the debates they trigger aren't)
    quota = int(os.environ.get("SCANS_PER_TENANT_PER_DAY", "20"))
    qkey = f"scanquota:{auth.tenant_id}:{date.today().isoformat()}"
    used = await request.app.state.redis.incr(qkey)
    if used == 1:
        await request.app.state.redis.expire(qkey, 172800)
    if used > quota:
        raise HTTPException(429, f"daily scan quota reached ({quota}/day)")

    row = ScanRun(
        tenant_id=auth.tenant_id, user_id=auth.user_id, spec_id=spec.id,
        spec_title=spec.title, universe=universe, top_k=body.top_k,
        progress_total=len(universe),
    )
    session.add(row)
    await session.flush()
    await request.app.state.arq.enqueue_job(
        "run_scan", str(row.id), str(auth.tenant_id), _queue_name=VALIDATION_QUEUE,
    )
    return {
        "id": str(row.id),
        "estimate": {
            "universe_size": len(universe),
            "est_seconds": max(2, len(universe) // 4),  # stub is near-instant
            "escalates_top_k": body.top_k,  # the debates SIH-C will run
        },
    }


def _serialize(r: ScanRun) -> dict:
    return {
        "id": str(r.id), "spec_id": str(r.spec_id) if r.spec_id else None,
        "spec_title": r.spec_title, "universe_size": len(r.universe or []),
        "status": r.status, "progress_done": r.progress_done,
        "progress_total": r.progress_total, "top_k": r.top_k,
        "results": r.results, "error": r.error,
        "created_at": r.created_at.isoformat(),
        "completed_at": r.completed_at.isoformat() if r.completed_at else None,
    }


@router.get("/{scan_id}")
async def get_scan(scan_id: uuid.UUID, auth: Auth, session: TenantSession):
    row = await session.get(ScanRun, scan_id)
    if row is None or row.user_id != auth.user_id:
        raise HTTPException(404, "scan not found")
    return _serialize(row)


@router.get("")
async def list_scans(auth: Auth, session: TenantSession, limit: int = 20):
    rows = (
        await session.execute(
            select(ScanRun).where(ScanRun.user_id == auth.user_id)
            .order_by(ScanRun.created_at.desc()).limit(min(limit, 100))
        )
    ).scalars().all()
    return {"items": [_serialize(r) for r in rows]}
