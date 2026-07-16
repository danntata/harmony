from fastapi import APIRouter
from sqlalchemy import select

from harmony_core.models import Signal

from ..deps import TenantSession

router = APIRouter(tags=["ideas"])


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
    }


@router.get("/ideas")
async def list_ideas(
    session: TenantSession,
    status: str = "active",
    limit: int = 50,
    ticker: str | None = None,
):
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
    rows = (await session.execute(query)).scalars().all()
    return {"items": [_serialize(s) for s in rows]}
