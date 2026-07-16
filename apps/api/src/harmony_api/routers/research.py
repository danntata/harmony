from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import select

from harmony_core.marketdata import get_candles
from harmony_core.models import Report, TenantSettings

from ..deps import Auth, TenantSession
from ..pdf import render_report_pdf

router = APIRouter(tags=["research"])


def _serialize(report: Report, full: bool = True) -> dict:
    base = {
        "id": str(report.id),
        "analysis_id": str(report.analysis_id),
        "ticker": report.ticker,
        "asset_class": report.asset_class,
        "trade_date": report.trade_date.isoformat(),
        "decision": report.decision,
        "created_at": report.created_at.isoformat(),
    }
    if full:
        base["sections"] = report.sections
    return base


async def _latest_report(session, ticker: str) -> Report | None:
    return (
        await session.execute(
            select(Report)
            .where(Report.ticker == ticker.upper())
            .order_by(Report.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


@router.get("/research/{ticker}")
async def get_research(ticker: str, session: TenantSession):
    latest = await _latest_report(session, ticker)
    history = (
        (
            await session.execute(
                select(Report)
                .where(Report.ticker == ticker.upper())
                .order_by(Report.created_at.desc())
                .limit(20)
            )
        )
        .scalars()
        .all()
    )
    return {
        "ticker": ticker.upper(),
        "latest": _serialize(latest) if latest else None,
        "history": [_serialize(r, full=False) for r in history],
    }


@router.get("/research/{ticker}/report.pdf")
async def export_report_pdf(ticker: str, auth: Auth, session: TenantSession):
    latest = await _latest_report(session, ticker)
    if latest is None:
        raise HTTPException(404, "no report for this ticker yet")
    settings = await session.get(TenantSettings, auth.tenant_id)
    brand = settings.brand_name if settings else "Harmony Capital"
    pdf_bytes = render_report_pdf(brand, _serialize(latest))
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{ticker.upper()}-memo-{latest.trade_date.isoformat()}.pdf"'
        },
    )


@router.get("/tickers/{ticker}/candles")
async def candles(
    ticker: str, request: Request, _auth: Auth, interval: str = "1d"
):
    if interval not in ("15m", "1h", "4h", "1d"):
        raise HTTPException(422, "interval must be one of 15m|1h|4h|1d")
    return await get_candles(request.app.state.redis, ticker.upper(), interval)
