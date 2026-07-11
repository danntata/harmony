from fastapi import APIRouter
from sqlalchemy import func, select

from harmony_core.models import Analysis, Report, Watchlist, WatchlistItem

from ..deps import Auth, TenantSession

router = APIRouter(prefix="/watchlist", tags=["watchlist"])

MAX_ITEMS = 50


async def _default_watchlist(session, auth) -> Watchlist:
    existing = (
        await session.execute(
            select(Watchlist).where(Watchlist.user_id == auth.user_id).limit(1)
        )
    ).scalar_one_or_none()
    if existing:
        return existing
    wl = Watchlist(tenant_id=auth.tenant_id, user_id=auth.user_id)
    session.add(wl)
    await session.flush()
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


@router.delete("/{ticker}", status_code=204)
async def remove_ticker(ticker: str, auth: Auth, session: TenantSession):
    wl = await _default_watchlist(session, auth)
    item = await session.get(WatchlistItem, (wl.id, ticker.upper().strip()))
    if item:
        await session.delete(item)
