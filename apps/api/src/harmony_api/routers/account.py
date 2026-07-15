"""GDPR self-service: full data export + account deletion (docs/12 §12.2).

Deletion cascades user-owned rows via FKs; analyses/reports are tenant assets
whose user link is anonymized (SET NULL). The user's JWTs are revoked via a
Redis denylist that outlives the stateless token.
"""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from harmony_core.models import (
    Analysis,
    Backtest,
    Holding,
    Membership,
    Notification,
    NotificationPreference,
    Portfolio,
    PortfolioSnapshot,
    PushSubscription,
    Strategy,
    User,
    Watchlist,
    WatchlistItem,
)

from ..auth import TOKEN_TTL, verify_password
from ..deps import Auth, TenantSession

router = APIRouter(prefix="/me", tags=["account"])


def _rows(items, fields) -> list[dict]:
    return [
        {f: (str(v) if v is not None and f.endswith("id") else v)
         for f in fields
         for v in [getattr(i, f)]}
        for i in items
    ]


@router.get("/export")
async def export_data(auth: Auth, session: TenantSession):
    """Everything linked to the requesting user, as one JSON bundle."""
    user = await session.get(User, auth.user_id)
    if user is None:
        raise HTTPException(401, "user no longer exists")

    async def all_of(model, *where):
        return (await session.execute(select(model).where(*where))).scalars().all()

    analyses = await all_of(Analysis, Analysis.user_id == auth.user_id)
    watchlists = await all_of(Watchlist, Watchlist.user_id == auth.user_id)
    watchlist_items = []
    for wl in watchlists:
        watchlist_items += await all_of(
            WatchlistItem, WatchlistItem.watchlist_id == wl.id
        )
    portfolios = await all_of(Portfolio, Portfolio.user_id == auth.user_id)
    holdings, snapshots = [], []
    for p in portfolios:
        holdings += await all_of(Holding, Holding.portfolio_id == p.id)
        snapshots += await all_of(
            PortfolioSnapshot, PortfolioSnapshot.portfolio_id == p.id
        )

    return {
        "format": "harmony-export-v1",
        "user": {
            "id": str(user.id), "email": user.email,
            "display_name": user.display_name, "timezone": user.timezone,
            "created_at": user.created_at.isoformat(),
            "mfa_enabled": user.mfa_enabled,
        },
        "memberships": _rows(
            await all_of(Membership, Membership.user_id == auth.user_id),
            ("tenant_id", "role"),
        ),
        "analyses": [
            {"id": str(a.id), "ticker": a.ticker, "status": a.status,
             "trade_date": a.trade_date.isoformat(),
             "created_at": a.created_at.isoformat()}
            for a in analyses
        ],
        "watchlist": [i.ticker for i in watchlist_items],
        "portfolios": [
            {"id": str(p.id), "name": p.name,
             "holdings": [
                 {"ticker": h.ticker, "quantity": float(h.quantity),
                  "cost_basis": float(h.cost_basis) if h.cost_basis else None,
                  "sector": h.sector}
                 for h in holdings if h.portfolio_id == p.id
             ],
             "snapshots": [
                 {"date": s.snapshot_date.isoformat(), "value": float(s.total_value)}
                 for s in snapshots if s.portfolio_id == p.id
             ]}
            for p in portfolios
        ],
        "strategies": [
            {"name": s.name, "version": s.version, "params": s.params}
            for s in await all_of(Strategy, Strategy.user_id == auth.user_id)
        ],
        "backtests": [
            {"id": str(b.id), "status": b.status, "params": b.params,
             "result_summary": {k: b.result.get(k) for k in
                                ("total_return_pct", "win_rate", "max_drawdown_pct")}}
            for b in await all_of(Backtest, Backtest.user_id == auth.user_id)
        ],
        "notifications": [
            {"type": n.notif_type, "title": n.title,
             "created_at": n.created_at.isoformat()}
            for n in await all_of(Notification, Notification.user_id == auth.user_id)
        ],
        "notification_preferences": _rows(
            await all_of(
                NotificationPreference,
                NotificationPreference.user_id == auth.user_id,
            ),
            ("notif_type", "channel", "enabled"),
        ),
    }


class DeleteAccount(BaseModel):
    password: str = Field(min_length=8, max_length=128)


@router.post("/delete", status_code=204)
async def delete_account(
    body: DeleteAccount, request: Request, auth: Auth, session: TenantSession
):
    user = await session.get(User, auth.user_id)
    if user is None:
        return
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(403, "password confirmation failed")

    # Push subscriptions have no FK cascade path through the tenant session
    for sub in (
        await session.execute(
            select(PushSubscription).where(PushSubscription.user_id == auth.user_id)
        )
    ).scalars().all():
        await session.delete(sub)

    # FK cascades handle memberships, watchlists, portfolios, notifications,
    # preferences, strategies, backtests; analyses.user_id is SET NULL.
    await session.delete(user)

    # Stateless JWTs stay valid until expiry — deny them explicitly.
    await request.app.state.redis.set(
        f"revoked:{auth.user_id}", "1", ex=int(TOKEN_TTL.total_seconds()) + 60
    )