"""PS-E — the Signal Journey: per-signal stage records + the board feed.

Composed from existing rows (harmony_core.journey); the board is filterable via
the PS-D grammar and unifies scan escalations (SIH-C) into one workflow view.
"""

import uuid
from collections import defaultdict

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import and_, select

from harmony_core.filters import build_signal_filters
from harmony_core.journey import compose_stages, current_stage, signal_journey
from harmony_core.models import (
    Analysis,
    OperatorNote,
    PaperOrder,
    PaperPosition,
    Report,
    Signal,
    SignalValidation,
)

from ..deps import TenantSession

router = APIRouter(tags=["journey"])


@router.get("/journey/{signal_id}")
async def get_journey(signal_id: uuid.UUID, session: TenantSession):
    """One signal's full journey — works for any historical signal."""
    j = await signal_journey(session, signal_id)
    if j is None:
        raise HTTPException(404, "signal not found")
    return j


@router.get("/journey")
async def journey_board(session: TenantSession, request: Request, limit: int = 100):
    """Board feed: signals + their current stage, filterable via PS-D. Batched
    fetch (no N+1) so the whole board is one pass over the related tables."""
    q = select(Signal).order_by(Signal.created_at.desc()).limit(min(limit, 300))
    # PS-D filters apply to the board too
    b = build_signal_filters(dict(request.query_params))
    if b.join_validation:
        q = q.join(SignalValidation, SignalValidation.signal_id == Signal.id)
    if b.conditions:
        q = q.where(and_(*b.conditions))
    signals = list((await session.execute(q)).scalars())
    if not signals:
        return {"stages": list(_stage_meta()), "items": []}

    sids = [s.id for s in signals]
    aids = [s.analysis_id for s in signals]

    analyses = {a.id: a for a in (await session.execute(
        select(Analysis).where(Analysis.id.in_(aids))
    )).scalars()}
    reports = {r.analysis_id: r for r in (await session.execute(
        select(Report).where(Report.analysis_id.in_(aids))
    )).scalars()}
    validations = {v.signal_id: v for v in (await session.execute(
        select(SignalValidation).where(SignalValidation.signal_id.in_(sids))
    )).scalars()}
    orders_by = defaultdict(list)
    for o in (await session.execute(
        select(PaperOrder).where(PaperOrder.signal_id.in_(sids)).order_by(PaperOrder.created_at)
    )).scalars():
        orders_by[o.signal_id].append(o)
    positions_by = defaultdict(list)
    for p in (await session.execute(
        select(PaperPosition).where(PaperPosition.signal_id.in_(sids))
    )).scalars():
        positions_by[p.signal_id].append(p)
    notes_by = defaultdict(list)
    for n in (await session.execute(
        select(OperatorNote).where(OperatorNote.signal_id.in_(sids)).order_by(OperatorNote.created_at)
    )).scalars():
        notes_by[n.signal_id].append(n)

    items = []
    for s in signals:
        analysis = analyses.get(s.analysis_id)
        stages = compose_stages(
            s, analysis, reports.get(s.analysis_id), validations.get(s.id),
            orders_by.get(s.id, []), positions_by.get(s.id, []), notes_by.get(s.id, []),
        )
        items.append({
            "signal": {
                "id": str(s.id), "ticker": s.ticker, "asset_class": s.asset_class,
                "timeframe": s.timeframe, "direction": s.direction, "rating": s.rating,
                "status": s.status, "operator_status": s.operator_status,
                "scan_id": str(analysis.scan_id) if analysis and analysis.scan_id else None,
                "created_at": s.created_at.isoformat(),
            },
            "current_stage": current_stage(stages),
            "stages": stages,
        })
    return {"stages": list(_stage_meta()), "items": items}


def _stage_meta():
    from harmony_core.journey import STAGE_LABELS, STAGES

    for key in STAGES:
        yield {"key": key, "label": STAGE_LABELS[key]}
