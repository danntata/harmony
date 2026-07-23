import uuid

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import and_, select

from harmony_core.filters import CRITERIA, build_signal_filters
from harmony_core.models import OperatorNote, Signal, SignalValidation

from ..deps import Auth, TenantSession

router = APIRouter(tags=["ideas"])


def _num(v) -> float | None:
    return float(v) if v is not None else None


def _validation_summary(v: SignalValidation | None) -> dict | None:
    """Compact quant-desk verdict for signal cards; None = job not enqueued
    (watch signals) and renders as no quant chip at all."""
    if v is None:
        return None
    return {
        "status": v.status,
        "conviction_score": _num(v.conviction_score),
        "win_rate": _num(v.win_rate),
        "mc_confidence": _num(v.mc_confidence),
        "cache_hit": v.cache_hit,
        "validated_against_at": (
            v.validated_against_at.isoformat() if v.validated_against_at else None
        ),
        "completed_at": v.completed_at.isoformat() if v.completed_at else None,
    }


def _serialize(s: Signal) -> dict:
    return {
        "id": str(s.id),
        "analysis_id": str(s.analysis_id),
        "ticker": s.ticker,
        "asset_class": s.asset_class,
        "timeframe": s.timeframe,
        "as_of_at": s.as_of_at.isoformat() if s.as_of_at else None,
        "direction": s.direction,
        "rating": s.rating,
        "confidence": float(s.confidence) if s.confidence is not None else None,
        "entry_low": float(s.entry_low) if s.entry_low is not None else None,
        "entry_high": float(s.entry_high) if s.entry_high is not None else None,
        "stop_loss": float(s.stop_loss) if s.stop_loss is not None else None,
        "take_profit": float(s.take_profit) if s.take_profit is not None else None,
        "position_size_pct": (
            float(s.position_size_pct) if s.position_size_pct is not None else None
        ),
        "price_at_signal": (
            float(s.price_at_signal) if s.price_at_signal is not None else None
        ),
        "reasoning": s.reasoning,
        "risk_factors": s.risk_factors,
        "horizon": s.horizon,
        "status": s.status,
        "outcome": s.outcome,
        "realized_move_pct": (
            float(s.realized_move_pct) if s.realized_move_pct is not None else None
        ),
        "close_price": float(s.close_price) if s.close_price is not None else None,
        "expires_at": s.expires_at.isoformat() if s.expires_at else None,
        "created_at": s.created_at.isoformat(),
        # FIN-B operator judgment (set from the Fincept command deck)
        "operator_status": s.operator_status,
    }


@router.get("/ideas/criteria")
async def ideas_criteria(auth: Auth):
    """PS-D: the shared filter grammar, so the web filter-bar and the API agree
    on field names and control types (single source of truth). Auth-gated (the
    web fetches it authenticated) — app metadata, not a public surface."""
    return {"criteria": CRITERIA}


@router.get("/ideas")
async def list_ideas(
    session: TenantSession,
    request: Request,
    status: str = "active",
    limit: int = 50,
    ticker: str | None = None,
):
    # legacy coarse view selector (active | closed | all) stays the base query
    query = select(Signal).limit(min(limit, 200))
    if ticker:
        query = query.where(Signal.ticker == ticker.upper().strip())
    if status == "active":
        query = query.where(Signal.status == "active").order_by(
            Signal.confidence.desc().nulls_last(), Signal.created_at.desc()
        )
    elif status == "closed":
        query = query.where(Signal.status != "active").order_by(
            Signal.closed_at.desc()
        )
    else:
        query = query.order_by(Signal.created_at.desc())

    # PS-D: layer the shared filter grammar on top (URL-encoded, indexed SQL).
    # `status`/`limit`/`ticker` are consumed above; everything else is a filter.
    b = build_signal_filters(dict(request.query_params))
    if b.join_validation:
        query = query.join(SignalValidation, SignalValidation.signal_id == Signal.id)
    if b.conditions:
        query = query.where(and_(*b.conditions))

    rows = (await session.execute(query)).scalars().all()
    validations = {
        v.signal_id: v
        for v in (
            await session.execute(
                select(SignalValidation).where(
                    SignalValidation.signal_id.in_([s.id for s in rows])
                )
            )
        ).scalars()
    } if rows else {}
    return {
        "items": [
            _serialize(s) | {"validation": _validation_summary(validations.get(s.id))}
            for s in rows
        ]
    }


@router.get("/ideas/{signal_id}/operator-notes")
async def operator_notes(signal_id: uuid.UUID, session: TenantSession):
    """FIN-B: the signal's operator audit thread (notes + status changes)."""
    signal = await session.get(Signal, signal_id)
    if signal is None:
        raise HTTPException(404, "signal not found")
    rows = (
        await session.execute(
            select(OperatorNote).where(OperatorNote.signal_id == signal_id)
            .order_by(OperatorNote.created_at)
        )
    ).scalars().all()
    return {
        "operator_status": signal.operator_status,
        "items": [{
            "author": n.author, "kind": n.kind, "body": n.body,
            "created_at": n.created_at.isoformat(),
        } for n in rows],
    }


@router.get("/ideas/{signal_id}/validation")
async def get_validation(signal_id: uuid.UUID, session: TenantSession):
    """Full quant-desk validation detail for the /validation surface.
    RLS scopes both lookups to the caller's tenant."""
    signal = await session.get(Signal, signal_id)
    if signal is None:
        raise HTTPException(404, "signal not found")
    v = (
        await session.execute(
            select(SignalValidation).where(SignalValidation.signal_id == signal_id)
        )
    ).scalar_one_or_none()
    if v is None:
        # watch signals are never validated; buy/sell rows exist from enqueue
        raise HTTPException(404, "no validation for this signal")
    artifacts = v.artifacts or {}
    vt = artifacts.get("_vt") or {}
    return {
        "signal": _serialize(signal),
        "status": v.status,
        "attempts": v.attempts,
        "error": v.error,
        "vt_run_id": v.vt_run_id,
        "cache_hit": v.cache_hit,
        "validated_against_at": (
            v.validated_against_at.isoformat() if v.validated_against_at else None
        ),
        "metrics": {
            "win_rate": _num(v.win_rate),
            "expectancy": _num(v.expectancy),
            "max_drawdown_pct": _num(v.max_drawdown_pct),
            "mc_confidence": _num(v.mc_confidence),
            "benchmark_excess": _num(v.benchmark_excess),
        },
        "walk_forward": v.walk_forward,
        "conviction_score": _num(v.conviction_score),
        "conviction_components": v.conviction_components,
        "formula_version": v.formula_version,
        "equity_curve": vt.get("equity_curve"),
        "trade_log": vt.get("trade_log"),
        "created_at": v.created_at.isoformat(),
        "completed_at": v.completed_at.isoformat() if v.completed_at else None,
    }
