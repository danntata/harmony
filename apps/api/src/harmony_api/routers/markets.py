from fastapi import APIRouter, Request
from sqlalchemy import func, select, text

from harmony_core.market import (
    earnings_calendar,
    fear_greed,
    indices_overview,
    sector_rotation,
)
from harmony_core.models import Analysis, Watchlist, WatchlistItem

from ..deps import Auth, TenantSession

router = APIRouter(tags=["markets"])


@router.get("/markets")
async def markets(request: Request, auth: Auth, session: TenantSession):
    redis = request.app.state.redis

    watchlist = set(
        (await session.execute(
            select(WatchlistItem.ticker)
            .join(Watchlist, Watchlist.id == WatchlistItem.watchlist_id)
            .where(Watchlist.user_id == auth.user_id)
        )).scalars().all()
    )

    trending = (
        await session.execute(
            select(Analysis.ticker, func.count().label("runs"))
            .where(Analysis.created_at >= text("now() - interval '7 days'"))
            .group_by(Analysis.ticker)
            .order_by(text("runs DESC"))
            .limit(10)
        )
    ).all()

    return {
        "indices": await indices_overview(redis),
        "sectors": await sector_rotation(redis),
        "fear_greed": await fear_greed(redis),
        "earnings": await earnings_calendar(redis, watchlist),
        "trending": [
            {"ticker": t, "runs": runs, "watched": t in watchlist}
            for t, runs in trending
        ],
    }
