import json
import logging
import os
import time
import uuid

import redis.asyncio as aioredis
from arq.connections import RedisSettings

from harmony_core.db import channel_for, make_engine, make_session_factory
from harmony_core.models import Analysis, AnalysisEvent, utcnow
from harmony_engine.runner import get_runner

log = logging.getLogger("harmony.worker")


async def startup(ctx):
    ctx["engine"] = make_engine()
    ctx["db"] = make_session_factory(ctx["engine"])
    ctx["redis"] = aioredis.from_url(os.environ["REDIS_URL"], decode_responses=True)


async def shutdown(ctx):
    await ctx["redis"].aclose()
    await ctx["engine"].dispose()


async def _emit(ctx, analysis_id: uuid.UUID, seq: int, event: str, data: dict) -> None:
    # Persist first (replay source of truth), then publish for live listeners.
    async with ctx["db"]() as session:
        session.add(
            AnalysisEvent(analysis_id=analysis_id, seq=seq, event_type=event, payload=data)
        )
        await session.commit()
    await ctx["redis"].publish(
        channel_for(analysis_id),
        json.dumps({"seq": seq, "event": event, "data": data}, default=str),
    )


async def _set_status(ctx, analysis_id: uuid.UUID, **fields) -> None:
    async with ctx["db"]() as session:
        analysis = await session.get(Analysis, analysis_id)
        if analysis:
            for key, value in fields.items():
                setattr(analysis, key, value)
            await session.commit()


async def run_analysis(ctx, analysis_id: str) -> None:
    aid = uuid.UUID(analysis_id)
    async with ctx["db"]() as session:
        analysis = await session.get(Analysis, aid)
        if analysis is None:
            log.warning("analysis %s not found, skipping", analysis_id)
            return
        ticker, trade_date = analysis.ticker, analysis.trade_date

    await _set_status(ctx, aid, status="running", started_at=utcnow())
    started = time.monotonic()
    seq = 0
    total_cost = 0.0

    try:
        runner = get_runner()
        async for ev in runner.run(ticker, trade_date.isoformat()):
            seq += 1
            await _emit(ctx, aid, seq, ev.event, ev.data)
            if ev.event == "agent.started":
                await _set_status(ctx, aid, current_node=ev.data.get("agent"))
            elif ev.event == "agent.completed":
                total_cost += float(ev.data.get("cost_usd") or 0)

        seq += 1
        await _emit(
            ctx,
            aid,
            seq,
            "analysis.completed",
            {
                "analysis_id": analysis_id,
                "duration_ms": int((time.monotonic() - started) * 1000),
                "total_cost_usd": round(total_cost, 4),
            },
        )
        await _set_status(ctx, aid, status="completed", completed_at=utcnow())
    except Exception as exc:  # noqa: BLE001 — the failure must reach the stream
        log.exception("analysis %s failed", analysis_id)
        seq += 1
        await _emit(
            ctx,
            aid,
            seq,
            "analysis.failed",
            {"error_code": "engine_error", "message": str(exc), "retryable": False},
        )
        await _set_status(ctx, aid, status="failed", error=str(exc), completed_at=utcnow())


class WorkerSettings:
    functions = [run_analysis]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(
        os.environ.get("REDIS_URL", "redis://localhost:6379")
    )
    max_jobs = int(os.environ.get("WORKER_MAX_JOBS", "4"))
    job_timeout = 1800  # real analyses run minutes, not seconds
