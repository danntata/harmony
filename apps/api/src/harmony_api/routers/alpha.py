"""VT-D: Alpha Zoo — factor catalog, guarded benches, ranked results.

The sidecar benches FIXED universes (sp500/csi300/btc-usdt). FX/metal
universes are refused with an explanation (cross-sectional factors need
breadth that a few pairs cannot provide) — never a silent bad number.
"""

import os
import uuid
from datetime import date

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from harmony_core.alphazoo import (
    SUPPORTED_UNIVERSES,
    VTAlphaClient,
    applicability_error,
    bench_estimate,
)
from harmony_core.models import AlphaBenchmark, WatchlistItem
from harmony_core.instruments import classify

from ..deps import Auth, TenantSession

router = APIRouter(prefix="/alpha", tags=["alpha"])

VALIDATION_QUEUE = "arq:validation"  # benches share the sidecar queue


@router.get("/catalog")
async def catalog(request: Request, auth: Auth):
    """All 460 factors with zoo/theme/universe metadata (sidecar, cached)."""
    try:
        return await VTAlphaClient().catalog(request.app.state.redis)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(503, f"alpha engine unavailable: {exc}") from None


@router.get("/universes")
async def universes(auth: Auth, session: TenantSession):
    """Supported bench universes + why the caller's watchlist may not be one."""
    tickers = (
        (await session.execute(select(WatchlistItem.ticker))).scalars().all()
    )
    classes = {classify(t) for t in tickers} if tickers else set()
    return {
        "supported": [
            {"id": key, **meta} for key, meta in SUPPORTED_UNIVERSES.items()
        ],
        "watchlist_classes": sorted(classes),
        "watchlist_benchable": bool(classes & {"equity", "index"}),
        "fx_note": applicability_error("watchlist", {"fx"}),
    }


class BenchIn(BaseModel):
    kind: str = Field(default="bench", pattern="^(bench|compare)$")
    zoo: str | None = Field(default=None, max_length=30)
    alpha_ids: list[str] | None = Field(default=None, max_length=50)
    universe: str = Field(max_length=30)
    period: str = Field(max_length=30, min_length=4)


@router.post("/bench", status_code=202)
async def kickoff_bench(
    body: BenchIn, request: Request, auth: Auth, session: TenantSession
):
    if body.kind == "bench" and not body.zoo:
        raise HTTPException(422, "bench needs a zoo")
    if body.kind == "compare" and not (body.alpha_ids and len(body.alpha_ids) >= 2):
        raise HTTPException(422, "compare needs at least two alpha_ids")

    # applicability guard: explanation, not a silent bad number
    tickers = (
        (await session.execute(select(WatchlistItem.ticker))).scalars().all()
    )
    classes = {classify(t) for t in tickers} if tickers else None
    denial = applicability_error(body.universe, classes)
    if denial:
        raise HTTPException(422, denial)

    # compute quota (benches are the heaviest thing a tenant can run)
    quota = int(os.environ.get("ALPHA_BENCHES_PER_TENANT_PER_DAY", "5"))
    qkey = f"alphaquota:{auth.tenant_id}:{date.today().isoformat()}"
    used = await request.app.state.redis.incr(qkey)
    if used == 1:
        await request.app.state.redis.expire(qkey, 172800)
    if used > quota:
        raise HTTPException(429, f"daily alpha bench quota reached ({quota}/day)")

    row = AlphaBenchmark(
        tenant_id=auth.tenant_id, user_id=auth.user_id, kind=body.kind,
        zoo=body.zoo, alpha_ids=body.alpha_ids,
        universe=body.universe, period=body.period,
    )
    session.add(row)
    await session.flush()
    await request.app.state.arq.enqueue_job(
        "run_alpha_bench", str(row.id), str(auth.tenant_id),
        _queue_name=VALIDATION_QUEUE,
    )
    return {
        "id": str(row.id),
        "estimate": bench_estimate(body.zoo, body.alpha_ids, body.universe),
        "quota_used_today": int(used), "quota_per_day": quota,
    }


def _serialize(row: AlphaBenchmark) -> dict:
    return {
        "id": str(row.id), "kind": row.kind, "zoo": row.zoo,
        "alpha_ids": row.alpha_ids, "universe": row.universe,
        "period": row.period, "status": row.status,
        "progress_done": row.progress_done, "progress_total": row.progress_total,
        "results": row.results, "error": row.error,
        "created_at": row.created_at.isoformat(),
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
    }


@router.get("/bench/{bench_id}")
async def bench_status(bench_id: uuid.UUID, auth: Auth, session: TenantSession):
    row = await session.get(AlphaBenchmark, bench_id)
    if row is None:
        raise HTTPException(404, "bench not found")
    return _serialize(row)


@router.get("/benches")
async def list_benches(auth: Auth, session: TenantSession, limit: int = 20):
    rows = (
        await session.execute(
            select(AlphaBenchmark).order_by(AlphaBenchmark.created_at.desc())
            .limit(min(limit, 100))
        )
    ).scalars().all()
    return {"items": [_serialize(r) for r in rows]}
