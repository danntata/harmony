"""Executive Dashboard aggregate: one call paints the whole page (docs/07 §1)."""

from fastapi import APIRouter, Request
from sqlalchemy import select

from harmony_core.models import (
    Analysis,
    Holding,
    Portfolio,
    PortfolioSnapshot,
    Report,
    Watchlist,
    WatchlistItem,
)
from harmony_core.valuation import risk_metrics, value_portfolio

from ..deps import Auth, TenantSession

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard")
async def dashboard(request: Request, auth: Auth, session: TenantSession):
    redis = request.app.state.redis

    # ── portfolio block ──────────────────────────────────────────────
    portfolio = (
        await session.execute(
            select(Portfolio).where(Portfolio.user_id == auth.user_id).limit(1)
        )
    ).scalar_one_or_none()
    portfolio_block = None
    holdings_tickers: list[str] = []
    if portfolio:
        valuation = await value_portfolio(session, redis, portfolio.id)
        snapshots = (
            (await session.execute(
                select(PortfolioSnapshot)
                .where(PortfolioSnapshot.portfolio_id == portfolio.id)
                .order_by(PortfolioSnapshot.snapshot_date)
                .limit(90)
            )).scalars().all()
        )
        holdings_tickers = [p["ticker"] for p in valuation["positions"]]
        first = float(snapshots[0].total_value) if snapshots else None
        month_pct = (
            round((valuation["total_value"] - first) / first * 100, 2)
            if first
            else None
        )
        portfolio_block = {
            "id": str(portfolio.id),
            "total_value": valuation["total_value"],
            "day_pnl": valuation["day_pnl"],
            "day_pnl_pct": valuation["day_pnl_pct"],
            "month_pct": month_pct,
            "allocation": [
                {"ticker": p["ticker"], "weight_pct": p["weight_pct"], "value": p["value"]}
                for p in valuation["positions"][:8]
            ],
            "risk": risk_metrics(valuation, snapshots),
            "spark": [
                {"date": s.snapshot_date.isoformat(), "value": float(s.total_value)}
                for s in snapshots
            ],
        }

    # ── latest decisions per ticker (watchlist strip + divergences) ──
    watchlist_rows = (
        (await session.execute(
            select(WatchlistItem.ticker)
            .join(Watchlist, Watchlist.id == WatchlistItem.watchlist_id)
            .where(Watchlist.user_id == auth.user_id)
        )).scalars().all()
    )
    interesting = set(watchlist_rows) | set(holdings_tickers)
    latest: dict[str, dict] = {}
    if interesting:
        reports = (
            (await session.execute(
                select(Report)
                .where(Report.ticker.in_(interesting))
                .order_by(Report.ticker, Report.created_at.desc())
            )).scalars().all()
        )
        for r in reports:
            if r.ticker not in latest:
                latest[r.ticker] = r.decision

    divergences = []
    for ticker in holdings_tickers:
        decision = latest.get(ticker)
        rating = (decision or {}).get("rating")
        if rating and rating <= 2:
            divergences.append(
                {
                    "ticker": ticker,
                    "rating": rating,
                    "action": decision.get("action"),
                    "message": f"You hold {ticker}; the latest analysis rates it {rating}/5.",
                }
            )

    # ── active analyses ──────────────────────────────────────────────
    active = (
        (await session.execute(
            select(Analysis)
            .where(
                Analysis.status.in_(("queued", "running")),
                Analysis.user_id == auth.user_id,
            )
            .order_by(Analysis.created_at.desc())
            .limit(10)
        )).scalars().all()
    )

    return {
        "portfolio": portfolio_block,
        "watchlist": [
            {"ticker": t, "decision": latest.get(t)} for t in watchlist_rows
        ],
        "ai_conviction": sorted(
            (
                {"ticker": t, **{k: d.get(k) for k in ("rating", "action", "confidence")}}
                for t, d in latest.items()
                if d.get("rating")
            ),
            key=lambda x: -(x["rating"] or 0),
        )[:6],
        "divergences": divergences,
        "active_analyses": [
            {
                "id": str(a.id),
                "ticker": a.ticker,
                "status": a.status,
                "current_node": a.current_node,
            }
            for a in active
        ],
    }
