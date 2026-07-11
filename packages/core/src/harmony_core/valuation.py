"""Portfolio valuation + risk metrics, shared by API (on-demand) and worker
(nightly snapshot cron). Prices come from the cached daily candles — N users
and the cron share one upstream fetch per ticker (docs/12 §12.1).
"""

import math
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .marketdata import get_candles
from .models import Holding, Portfolio, PortfolioSnapshot

MIN_SNAPSHOTS_FOR_SHARPE = 30
TRADING_DAYS = 252


async def price_of(redis, ticker: str) -> tuple[float | None, float | None]:
    """(last_close, prev_close) from cached candles."""
    payload = await get_candles(redis, ticker)
    candles = payload.get("candles") or []
    if not candles:
        return None, None
    last = float(candles[-1]["close"])
    prev = float(candles[-2]["close"]) if len(candles) > 1 else last
    return last, prev


async def value_portfolio(session: AsyncSession, redis, portfolio_id) -> dict:
    holdings = (
        (await session.execute(
            select(Holding).where(Holding.portfolio_id == portfolio_id)
        )).scalars().all()
    )
    positions = []
    total = prev_total = cost_total = 0.0
    for h in holdings:
        last, prev = await price_of(redis, h.ticker)
        qty = float(h.quantity)
        value = (last or 0.0) * qty
        cost = float(h.cost_basis) * qty if h.cost_basis is not None else None
        positions.append(
            {
                "id": str(h.id),
                "ticker": h.ticker,
                "quantity": qty,
                "sector": h.sector,
                "cost_basis": float(h.cost_basis) if h.cost_basis is not None else None,
                "opened_at": h.opened_at.isoformat() if h.opened_at else None,
                "price": last,
                "value": round(value, 2),
                "day_change_pct": (
                    round((last - prev) / prev * 100, 2) if last and prev else None
                ),
                "pnl": round(value - cost, 2) if cost is not None else None,
                "pnl_pct": (
                    round((value - cost) / cost * 100, 2) if cost else None
                ),
            }
        )
        total += value
        prev_total += (prev or last or 0.0) * qty
        cost_total += cost or 0.0
    for p in positions:
        p["weight_pct"] = round(p["value"] / total * 100, 2) if total else 0.0
    return {
        "total_value": round(total, 2),
        "prev_close_value": round(prev_total, 2),
        "day_pnl": round(total - prev_total, 2),
        "day_pnl_pct": (
            round((total - prev_total) / prev_total * 100, 2) if prev_total else None
        ),
        "total_cost": round(cost_total, 2) if cost_total else None,
        "positions": sorted(positions, key=lambda p: -p["value"]),
    }


def risk_metrics(valuation: dict, snapshots: list[PortfolioSnapshot]) -> dict:
    positions = valuation["positions"]
    total = valuation["total_value"] or 0.0

    weights = [p["value"] / total for p in positions if total]
    hhi = sum(w * w for w in weights)
    sectors: dict[str, float] = {}
    for p in positions:
        sectors[p["sector"]] = sectors.get(p["sector"], 0.0) + p["value"]

    sharpe = None
    if len(snapshots) >= MIN_SNAPSHOTS_FOR_SHARPE:
        values = [float(s.total_value) for s in snapshots]
        returns = [
            (b - a) / a for a, b in zip(values, values[1:]) if a
        ]
        if returns:
            mean = sum(returns) / len(returns)
            var = sum((r - mean) ** 2 for r in returns) / len(returns)
            std = math.sqrt(var)
            sharpe = round(mean / std * math.sqrt(TRADING_DAYS), 2) if std else None

    top = positions[0] if positions else None
    return {
        "top_position": (
            {"ticker": top["ticker"], "weight_pct": top["weight_pct"]} if top else None
        ),
        "concentration_warning": bool(top and top["weight_pct"] > 30),
        "diversification_score": round((1 - hhi) * 100) if weights else None,  # 0-100
        "sector_exposure": [
            {"sector": s, "value": round(v, 2), "weight_pct": round(v / total * 100, 1)}
            for s, v in sorted(sectors.items(), key=lambda kv: -kv[1])
            if total
        ],
        "sharpe": sharpe,
        "sharpe_status": (
            "ok" if sharpe is not None
            else f"collecting data ({len(snapshots)}/{MIN_SNAPSHOTS_FOR_SHARPE} daily snapshots)"
        ),
    }


async def snapshot_portfolio(session: AsyncSession, redis, portfolio: Portfolio) -> None:
    """Upsert today's snapshot (idempotent — cron reruns are safe)."""
    valuation = await value_portfolio(session, redis, portfolio.id)
    today = date.today()
    existing = await session.get(PortfolioSnapshot, (portfolio.id, today))
    positions = {p["ticker"]: p["value"] for p in valuation["positions"]}
    if existing:
        existing.total_value = valuation["total_value"]
        existing.total_cost = valuation["total_cost"]
        existing.positions = positions
    else:
        session.add(
            PortfolioSnapshot(
                portfolio_id=portfolio.id,
                snapshot_date=today,
                tenant_id=portfolio.tenant_id,
                total_value=valuation["total_value"],
                total_cost=valuation["total_cost"],
                positions=positions,
            )
        )
