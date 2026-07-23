import os
import uuid
from datetime import date

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from harmony_core.instruments import classify
from harmony_core.models import Analysis

from ..deps import Auth, TenantSession
from ..rate_limit import check_tenant_concurrency, check_user_daily_limit
from ..sse import event_stream

router = APIRouter(tags=["analyses"])


class CreateAnalysis(BaseModel):
    ticker: str = Field(min_length=1, max_length=20)
    trade_date: date | None = None
    max_debate_rounds: int | None = Field(default=None, ge=1, le=3)
    timeframe: str = Field(default="1d", pattern="^(15m|1h|4h|1d)$")


def _serialize(a: Analysis) -> dict:
    return {
        "id": str(a.id),
        "ticker": a.ticker,
        "asset_class": a.asset_class,
        "timeframe": a.timeframe,
        "as_of_at": a.as_of_at.isoformat() if a.as_of_at else None,
        "source": a.source,
        "trade_date": a.trade_date.isoformat(),
        "status": a.status,
        "current_node": a.current_node,
        "config_snapshot": a.config_snapshot,
        "error": a.error,
        "created_at": a.created_at.isoformat(),
        "started_at": a.started_at.isoformat() if a.started_at else None,
        "completed_at": a.completed_at.isoformat() if a.completed_at else None,
    }


@router.post("/analyses", status_code=202)
async def create_analysis(
    body: CreateAnalysis, request: Request, auth: Auth, session: TenantSession
):
    await check_user_daily_limit(request.app.state.redis, auth.user_id)
    await check_tenant_concurrency(session, auth.tenant_id)

    ticker = body.ticker.upper().strip().rstrip("+")

    # PS-A degradation matrix: a specific, actionable block/label when the
    # data key this run needs is missing (never a generic error). STRICT mode
    # (real deployments) hard-blocks; dev proceeds on labeled stub data.
    from harmony_core.integrations import missing_data_key

    warning = await missing_data_key(
        request.app.state.redis, classify(ticker), body.timeframe
    )
    strict = os.environ.get("STRICT_DATA_REQUIREMENTS") == "1" or (
        await request.app.state.redis.get("config:strict_data") == "1"
    )
    if warning and strict:
        raise HTTPException(422, warning)
    from datetime import datetime, timezone

    from harmony_core.timeframes import last_closed_boundary

    # FX-B as-of semantics: every run anchors to the last CLOSED candle of
    # its timeframe — two H4 runs 4h apart get distinct anchors.
    anchor = last_closed_boundary(datetime.now(timezone.utc), body.timeframe)
    analysis = Analysis(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        ticker=ticker,
        asset_class=classify(ticker),
        timeframe=body.timeframe,
        as_of_at=anchor,
        trade_date=body.trade_date or anchor.date(),
        config_snapshot=(
            {"max_debate_rounds": body.max_debate_rounds}
            if body.max_debate_rounds
            else {}
        ),
    )
    session.add(analysis)
    await session.flush()
    await request.app.state.arq.enqueue_job(
        "run_analysis", str(analysis.id), str(auth.tenant_id)
    )
    return {"id": str(analysis.id), "status": "queued", "ticker": analysis.ticker}


@router.get("/analyses")
async def list_analyses(session: TenantSession, limit: int = 50):
    rows = (
        (
            await session.execute(
                select(Analysis).order_by(Analysis.created_at.desc()).limit(min(limit, 200))
            )
        )
        .scalars()
        .all()
    )
    return {"items": [_serialize(a) for a in rows]}


@router.get("/analyses/{analysis_id}")
async def get_analysis(analysis_id: uuid.UUID, session: TenantSession):
    analysis = await session.get(Analysis, analysis_id)
    if analysis is None:
        raise HTTPException(404, "analysis not found")
    return _serialize(analysis)


@router.get("/analyses/{analysis_id}/events")
async def stream_analysis_events(
    analysis_id: uuid.UUID, request: Request, auth: Auth
):
    # Deliberately NOT the TenantSession dependency: FastAPI keeps generator
    # deps open until the response completes, so a session dep would pin a
    # pooled DB connection for the whole life of every SSE stream — 500
    # subscribers starved the pool in the Phase 12 load test. Short-lived
    # session here; the stream itself only touches Redis + its own replay
    # session inside event_stream.
    from sqlalchemy import text as sql_text

    async with request.app.state.db() as session:
        await session.execute(
            sql_text("SELECT set_config('app.tenant_id', :tid, true)"),
            {"tid": str(auth.tenant_id)},
        )
        if await session.get(Analysis, analysis_id) is None:
            raise HTTPException(404, "analysis not found")
    last_event_id = int(request.headers.get("last-event-id") or 0)
    return StreamingResponse(
        event_stream(request.app, auth.tenant_id, analysis_id, last_event_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
