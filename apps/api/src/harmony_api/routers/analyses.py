import uuid
from datetime import date

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from harmony_core.models import Analysis

from ..sse import event_stream

router = APIRouter(tags=["analyses"])


class CreateAnalysis(BaseModel):
    ticker: str = Field(min_length=1, max_length=20)
    trade_date: date | None = None


def _serialize(a: Analysis) -> dict:
    return {
        "id": str(a.id),
        "ticker": a.ticker,
        "trade_date": a.trade_date.isoformat(),
        "status": a.status,
        "current_node": a.current_node,
        "error": a.error,
        "created_at": a.created_at.isoformat(),
        "started_at": a.started_at.isoformat() if a.started_at else None,
        "completed_at": a.completed_at.isoformat() if a.completed_at else None,
    }


@router.post("/analyses", status_code=202)
async def create_analysis(body: CreateAnalysis, request: Request):
    analysis = Analysis(
        ticker=body.ticker.upper().strip(),
        trade_date=body.trade_date or date.today(),
    )
    async with request.app.state.db() as session:
        session.add(analysis)
        await session.commit()
    await request.app.state.arq.enqueue_job("run_analysis", str(analysis.id))
    return {"id": str(analysis.id), "status": "queued", "ticker": analysis.ticker}


@router.get("/analyses")
async def list_analyses(request: Request, limit: int = 50):
    async with request.app.state.db() as session:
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
async def get_analysis(analysis_id: uuid.UUID, request: Request):
    async with request.app.state.db() as session:
        analysis = await session.get(Analysis, analysis_id)
    if analysis is None:
        raise HTTPException(404, "analysis not found")
    return _serialize(analysis)


@router.get("/analyses/{analysis_id}/events")
async def stream_analysis_events(analysis_id: uuid.UUID, request: Request):
    async with request.app.state.db() as session:
        if await session.get(Analysis, analysis_id) is None:
            raise HTTPException(404, "analysis not found")
    last_event_id = int(request.headers.get("last-event-id") or 0)
    return StreamingResponse(
        event_stream(request.app, analysis_id, last_event_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
