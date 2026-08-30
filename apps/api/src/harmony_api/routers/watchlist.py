import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from harmony_core.models import Analysis, Report, Watchlist, WatchlistItem

from ..deps import Auth, TenantSession

router = APIRouter(prefix="/watchlist", tags=["watchlist"])

MAX_ITEMS = 50

# Cadence cost guardrail (FX-B): runs/day at each timeframe (24/5 session)
RUNS_PER_DAY = {"15m": 96, "1h": 24, "4h": 6, "1d": 1}
COST_PER_RUN = {"stub": 0.45, "real": 1.50}


def _est_cost_per_day(timeframe: str) -> float:
    mode = os.environ.get("ENGINE_MODE", "stub")
    return round(RUNS_PER_DAY[timeframe] * COST_PER_RUN.get(mode, 1.5), 2)


async def _default_watchlist(session, auth) -> Watchlist:
    existing = (
        await session.execute(
            select(Watchlist).where(Watchlist.user_id == auth.user_id).limit(1)
        )
    ).scalar_one_or_none()
    if existing:
        return existing

    # Lost-race guard. Migration 0027's unique constraint is what makes
    # one-per-user true; this turns losing the race into "use the row the
    # winner made" rather than a 500.
    #
    # begin_nested, not a plain flush: a SAVEPOINT rolls back only the failed
    # insert. A bare rollback would abort the transaction that tenant_session
    # owns, taking the app.tenant_id GUC with it and breaking the rest of the
    # request.
    from sqlalchemy.exc import IntegrityError

    wl = Watchlist(tenant_id=auth.tenant_id, user_id=auth.user_id)
    try:
        async with session.begin_nested():
            session.add(wl)
            await session.flush()
    except IntegrityError:
        wl = (
            await session.execute(
                select(Watchlist).where(Watchlist.user_id == auth.user_id).limit(1)
            )
        ).scalar_one()
    return wl


@router.get("")
async def get_watchlist(auth: Auth, session: TenantSession):
    wl = await _default_watchlist(session, auth)
    items = (
        (
            await session.execute(
                select(WatchlistItem)
                .where(WatchlistItem.watchlist_id == wl.id)
                .order_by(WatchlistItem.added_at.desc())
            )
        )
        .scalars()
        .all()
    )
    tickers = [i.ticker for i in items]
    latest: dict[str, dict] = {}
    last_analyzed: dict[str, str] = {}
    if tickers:
        reports = (
            (
                await session.execute(
                    select(Report)
                    .where(Report.ticker.in_(tickers))
                    .order_by(Report.ticker, Report.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        for r in reports:
            if r.ticker not in latest:  # first = newest per ticker
                latest[r.ticker] = r.decision
                last_analyzed[r.ticker] = r.created_at.isoformat()
    return {
        "items": [
            {
                "ticker": i.ticker,
                "timeframe": i.timeframe,
                "auto_analyze": i.auto_analyze,
                "est_cost_per_day": (
                    _est_cost_per_day(i.timeframe) if i.auto_analyze else None
                ),
                "added_at": i.added_at.isoformat(),
                "decision": latest.get(i.ticker),
                "last_analyzed": last_analyzed.get(i.ticker),
            }
            for i in items
        ]
    }


@router.put("/{ticker}", status_code=204)
async def add_ticker(ticker: str, auth: Auth, session: TenantSession):
    wl = await _default_watchlist(session, auth)
    count = (
        await session.execute(
            select(func.count()).select_from(WatchlistItem).where(
                WatchlistItem.watchlist_id == wl.id
            )
        )
    ).scalar_one()
    symbol = ticker.upper().strip()
    exists = await session.get(WatchlistItem, (wl.id, symbol))
    if exists is None and count < MAX_ITEMS:
        session.add(
            WatchlistItem(watchlist_id=wl.id, ticker=symbol, tenant_id=auth.tenant_id)
        )


class ItemConfig(BaseModel):
    timeframe: str = Field(default="1d", pattern="^(15m|1h|4h|1d)$")
    auto_analyze: bool = False
    confirm_cost: bool = False


@router.patch("/{ticker}/config")
async def configure_item(
    ticker: str, body: ItemConfig, auth: Auth, session: TenantSession
):
    """Set an item's timeframe + candle-close auto-analysis. Enabling auto
    requires confirming the estimated cost/day (FX-B cadence guardrail)."""
    wl = await _default_watchlist(session, auth)
    item = await session.get(WatchlistItem, (wl.id, ticker.upper().strip()))
    if item is None:
        raise HTTPException(404, "ticker is not on your watchlist")

    estimate = _est_cost_per_day(body.timeframe)
    if body.auto_analyze and not body.confirm_cost:
        raise HTTPException(
            422,
            detail={
                "message": (
                    f"auto-analysis at {body.timeframe} runs "
                    f"{RUNS_PER_DAY[body.timeframe]}×/day — confirm the estimated "
                    f"cost with confirm_cost=true"
                ),
                "runs_per_day": RUNS_PER_DAY[body.timeframe],
                "est_cost_per_day_usd": estimate,
            },
        )
    item.timeframe = body.timeframe
    item.auto_analyze = body.auto_analyze
    return {
        "ticker": item.ticker,
        "timeframe": item.timeframe,
        "auto_analyze": item.auto_analyze,
        "est_cost_per_day": estimate if body.auto_analyze else None,
    }


@router.delete("/{ticker}", status_code=204)
async def remove_ticker(ticker: str, auth: Auth, session: TenantSession):
    wl = await _default_watchlist(session, auth)
    item = await session.get(WatchlistItem, (wl.id, ticker.upper().strip()))
    if item:
        await session.delete(item)
