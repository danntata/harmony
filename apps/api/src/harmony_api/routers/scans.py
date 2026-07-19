"""SIH-B: strategy-first market scans.

Kick off a scan of a saved StrategySpec across a market universe; the worker
ranks every market by current fit (Tier 1 of the funnel) and writes progress +
ranked results to the row. The top matches escalate to the analysis pipeline
in SIH-C. Applicability-guarded and quota'd like the Alpha Zoo bench.
"""

import os
import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from harmony_core.instruments import classify
from harmony_core.models import (
    Analysis,
    Report,
    ScanRun,
    Signal,
    SignalValidation,
    StrategySpec,
)
from harmony_core.scanner import DEFAULT_SCAN_UNIVERSE, scan_applicability

from ..deps import Auth, TenantSession
from ..rate_limit import check_user_daily_limit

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


async def _escalations(session, scan_id: uuid.UUID) -> list[dict]:
    """Rollup of the analyses this scan escalated: per ticker, the debate
    status + PM rating + VT conviction, for the Mission Control view."""
    analyses = (
        await session.execute(
            select(Analysis).where(Analysis.scan_id == scan_id)
            .order_by(Analysis.created_at)
        )
    ).scalars().all()
    if not analyses:
        return []
    aids = [a.id for a in analyses]
    reports = {
        r.analysis_id: r for r in (
            await session.execute(select(Report).where(Report.analysis_id.in_(aids)))
        ).scalars()
    }
    signals = {
        s.analysis_id: s for s in (
            await session.execute(select(Signal).where(Signal.analysis_id.in_(aids)))
        ).scalars()
    }
    sig_ids = [s.id for s in signals.values()]
    validations = {
        v.signal_id: v for v in (
            await session.execute(
                select(SignalValidation).where(SignalValidation.signal_id.in_(sig_ids))
            )
        ).scalars()
    } if sig_ids else {}

    out = []
    for a in analyses:
        report = reports.get(a.id)
        decision = (report.decision or {}) if report else {}
        signal = signals.get(a.id)
        val = validations.get(signal.id) if signal else None
        out.append({
            "ticker": a.ticker,
            "analysis_id": str(a.id),
            "status": a.status,
            "rating": decision.get("rating"),
            "action": decision.get("action"),
            "signal_id": str(signal.id) if signal else None,
            "direction": signal.direction if signal else None,
            "conviction_score": (
                float(val.conviction_score)
                if val and val.conviction_score is not None else None
            ),
            "validation_status": val.status if val else None,
        })
    return out


@router.get("/{scan_id}")
async def get_scan(scan_id: uuid.UUID, auth: Auth, session: TenantSession):
    row = await session.get(ScanRun, scan_id)
    if row is None or row.user_id != auth.user_id:
        raise HTTPException(404, "scan not found")
    return _serialize(row) | {"escalations": await _escalations(session, scan_id)}


@router.post("/{scan_id}/escalate", status_code=202)
async def escalate(scan_id: uuid.UUID, request: Request, auth: Auth,
                   session: TenantSession):
    """Tier 2: escalate the top-K matched markets into the existing analysis →
    validation → conviction pipeline, threaded under the scan. The expensive
    debate fires on exactly these K, never the whole universe."""
    row = await session.get(ScanRun, scan_id)
    if row is None or row.user_id != auth.user_id:
        raise HTTPException(404, "scan not found")
    if row.status != "completed":
        raise HTTPException(409, "scan is not complete yet")

    # idempotent: if already escalated, return the current rollup
    existing = await _escalations(session, scan_id)
    if existing:
        return {"escalated": len(existing), "already": True}

    top = [r for r in (row.results or []) if r.get("score", 0) > 0][:row.top_k]
    if not top:
        raise HTTPException(422, "no market scored above zero — nothing to escalate")

    escalated = 0
    for match in top:
        try:  # each escalated analysis counts against the daily budget
            await check_user_daily_limit(request.app.state.redis, auth.user_id)
        except HTTPException:
            break  # budget exhausted — escalate what fit, report it
        ticker = match["ticker"]
        analysis = Analysis(
            tenant_id=auth.tenant_id, user_id=auth.user_id, ticker=ticker,
            asset_class=classify(ticker),
            trade_date=datetime.now(timezone.utc).date(),
            source="scan", scan_id=row.id,
        )
        session.add(analysis)
        await session.flush()
        await request.app.state.arq.enqueue_job(
            "run_analysis", str(analysis.id), str(auth.tenant_id)
        )
        escalated += 1

    return {"escalated": escalated, "of": len(top), "already": False}


@router.get("")
async def list_scans(auth: Auth, session: TenantSession, limit: int = 20):
    rows = (
        await session.execute(
            select(ScanRun).where(ScanRun.user_id == auth.user_id)
            .order_by(ScanRun.created_at.desc()).limit(min(limit, 100))
        )
    ).scalars().all()
    return {"items": [_serialize(r) for r in rows]}
