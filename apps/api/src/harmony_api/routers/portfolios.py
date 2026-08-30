import uuid
from datetime import date

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from harmony_core.models import Holding, Portfolio, PortfolioSnapshot
from harmony_core.valuation import snapshot_portfolio, value_portfolio

from ..deps import Auth, TenantSession

router = APIRouter(prefix="/portfolios", tags=["portfolios"])

MAX_HOLDINGS = 200


async def _owned(session, auth, portfolio_id) -> Portfolio:
    p = await session.get(Portfolio, portfolio_id)
    if p is None or p.user_id != auth.user_id:
        raise HTTPException(404, "portfolio not found")
    return p


async def _default_portfolio(session, auth) -> Portfolio:
    p = (
        await session.execute(
            select(Portfolio).where(Portfolio.user_id == auth.user_id).limit(1)
        )
    ).scalar_one_or_none()
    if p is None:
        # Lost-race guard. Migration 0027's unique constraint is what makes
        # one-per-user true; this turns losing the race into "use the row the
        # winner made" rather than a 500.
        #
        # begin_nested, not a plain flush: a SAVEPOINT rolls back only the
        # failed insert. A bare rollback would abort the transaction that
        # tenant_session owns, taking the app.tenant_id GUC with it and
        # breaking the rest of the request.
        from sqlalchemy.exc import IntegrityError

        p = Portfolio(tenant_id=auth.tenant_id, user_id=auth.user_id)
        try:
            async with session.begin_nested():
                session.add(p)
                await session.flush()
        except IntegrityError:
            p = (
                await session.execute(
                    select(Portfolio).where(Portfolio.user_id == auth.user_id).limit(1)
                )
            ).scalar_one()
    return p


class HoldingIn(BaseModel):
    ticker: str = Field(min_length=1, max_length=20)
    quantity: float = Field(gt=0)
    cost_basis: float | None = Field(default=None, ge=0)
    sector: str = Field(default="Unassigned", max_length=40)
    opened_at: date | None = None

    def normalized(self) -> "HoldingIn":
        return self.model_copy(update={"ticker": self.ticker.upper().strip()})


@router.get("")
async def get_default_portfolio(request: Request, auth: Auth, session: TenantSession):
    p = await _default_portfolio(session, auth)
    valuation = await value_portfolio(session, request.app.state.redis, p.id)
    snapshots = (
        (await session.execute(
            select(PortfolioSnapshot)
            .where(PortfolioSnapshot.portfolio_id == p.id)
            .order_by(PortfolioSnapshot.snapshot_date)
        )).scalars().all()
    )
    from harmony_core.valuation import risk_metrics

    return {
        "id": str(p.id),
        "name": p.name,
        "valuation": valuation,
        "risk": risk_metrics(valuation, snapshots),
        "snapshots": [
            {"date": s.snapshot_date.isoformat(), "value": float(s.total_value)}
            for s in snapshots
        ],
    }


@router.post("/holdings", status_code=201)
async def add_holding(body: HoldingIn, auth: Auth, session: TenantSession):
    body = body.normalized()
    p = await _default_portfolio(session, auth)
    existing = (
        await session.execute(
            select(Holding).where(
                Holding.portfolio_id == p.id, Holding.ticker == body.ticker
            )
        )
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(409, f"{body.ticker} already in portfolio — edit it instead")
    count = len(
        (await session.execute(select(Holding.id).where(Holding.portfolio_id == p.id)))
        .scalars().all()
    )
    if count >= MAX_HOLDINGS:
        raise HTTPException(422, f"portfolio holding limit ({MAX_HOLDINGS}) reached")
    session.add(
        Holding(portfolio_id=p.id, tenant_id=auth.tenant_id, **body.model_dump())
    )
    return {"ok": True}


@router.put("/holdings/{holding_id}")
async def update_holding(
    holding_id: uuid.UUID, body: HoldingIn, auth: Auth, session: TenantSession
):
    body = body.normalized()
    h = await session.get(Holding, holding_id)
    if h is None:
        raise HTTPException(404, "holding not found")
    await _owned(session, auth, h.portfolio_id)
    for key, value in body.model_dump().items():
        setattr(h, key, value)
    return {"ok": True}


@router.delete("/holdings/{holding_id}", status_code=204)
async def delete_holding(holding_id: uuid.UUID, auth: Auth, session: TenantSession):
    h = await session.get(Holding, holding_id)
    if h is None:
        return
    await _owned(session, auth, h.portfolio_id)
    await session.delete(h)


class BulkImport(BaseModel):
    rows: list[HoldingIn] = Field(max_length=MAX_HOLDINGS)
    dry_run: bool = True
    replace: bool = False  # true = replace all holdings with the import


@router.post("/import")
async def bulk_import(body: BulkImport, auth: Auth, session: TenantSession):
    """CSV import target: client parses + maps columns, we validate + commit.

    dry_run=true returns per-row validation without writing (the preview step).
    """
    p = await _default_portfolio(session, auth)
    seen: set[str] = set()
    results = []
    valid_rows = []
    for i, row in enumerate(body.rows):
        row = row.normalized()
        problems = []
        if row.ticker in seen:
            problems.append("duplicate ticker in file")
        seen.add(row.ticker)
        if not row.ticker.replace(".", "").replace("-", "").isalnum():
            problems.append("ticker has invalid characters")
        results.append({"row": i, "ticker": row.ticker, "problems": problems})
        if not problems:
            valid_rows.append(row)

    invalid = [r for r in results if r["problems"]]
    if body.dry_run:
        return {"valid": len(valid_rows), "invalid": len(invalid), "rows": results}
    if invalid:
        raise HTTPException(422, "fix invalid rows before importing")

    if body.replace:
        for h in (
            await session.execute(select(Holding).where(Holding.portfolio_id == p.id))
        ).scalars().all():
            await session.delete(h)
        await session.flush()
        existing_tickers = set()
    else:
        existing_tickers = set(
            (await session.execute(
                select(Holding.ticker).where(Holding.portfolio_id == p.id)
            )).scalars().all()
        )

    imported = 0
    for row in valid_rows:
        if row.ticker in existing_tickers:
            continue  # merge mode: keep existing entries
        session.add(
            Holding(portfolio_id=p.id, tenant_id=auth.tenant_id, **row.model_dump())
        )
        imported += 1
    p.source = "csv"
    return {"imported": imported, "skipped_existing": len(valid_rows) - imported}


@router.post("/snapshot", status_code=204)
async def take_snapshot(request: Request, auth: Auth, session: TenantSession):
    """On-demand snapshot (the nightly worker cron does this automatically)."""
    p = await _default_portfolio(session, auth)
    await snapshot_portfolio(session, request.app.state.redis, p)
