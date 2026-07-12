"""Strategy Lab API: saved strategies (versioned) + backtests with cost
guardrails. Tier gating attaches when billing un-defers (currently every
member may run backtests, still subject to the cost ceiling)."""

import os
import uuid
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from harmony_core.backtest import estimate_cost, rebalance_dates
from harmony_core.models import Backtest, Strategy

from ..deps import Auth, TenantSession

router = APIRouter(prefix="/lab", tags=["lab"])

MAX_TICKERS = 10
MAX_RANGE_DAYS = 150  # candle history is ~130 trading days


def _ceiling() -> float:
    return float(os.environ.get("BACKTEST_COST_CEILING_USD", "20"))


class StrategyParams(BaseModel):
    tickers: list[str] = Field(min_length=1, max_length=MAX_TICKERS)
    cadence: str = Field(default="weekly", pattern="^(weekly|monthly)$")
    max_debate_rounds: int = Field(default=1, ge=1, le=3)
    min_rating: int = Field(default=4, ge=3, le=5)

    def normalized(self) -> dict:
        return {
            **self.model_dump(),
            "tickers": sorted({t.upper().strip() for t in self.tickers}),
        }


class StrategyIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    params: StrategyParams


class BacktestIn(BaseModel):
    strategy_id: uuid.UUID
    start: date | None = None
    end: date | None = None
    confirm_cost: bool = False


def _serialize_strategy(s: Strategy) -> dict:
    return {
        "id": str(s.id), "name": s.name, "version": s.version,
        "params": s.params, "created_at": s.created_at.isoformat(),
    }


@router.get("/strategies")
async def list_strategies(auth: Auth, session: TenantSession):
    rows = (
        (await session.execute(
            select(Strategy).where(Strategy.user_id == auth.user_id)
            .order_by(Strategy.name, Strategy.version.desc())
        )).scalars().all()
    )
    latest: dict[str, Strategy] = {}
    for s in rows:
        latest.setdefault(s.name, s)  # first = newest version per name
    return {"items": [_serialize_strategy(s) for s in latest.values()],
            "all_versions": [_serialize_strategy(s) for s in rows]}


@router.post("/strategies", status_code=201)
async def save_strategy(body: StrategyIn, auth: Auth, session: TenantSession):
    prior = (
        (await session.execute(
            select(Strategy).where(
                Strategy.user_id == auth.user_id, Strategy.name == body.name
            ).order_by(Strategy.version.desc()).limit(1)
        )).scalars().first()
    )
    strategy = Strategy(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        name=body.name,
        version=(prior.version + 1) if prior else 1,
        params=body.params.normalized(),
    )
    session.add(strategy)
    await session.flush()
    return _serialize_strategy(strategy)


def _resolve_range(body: BacktestIn) -> tuple[date, date]:
    end = body.end or date.today()
    start = body.start or (end - timedelta(days=90))
    if start >= end:
        raise HTTPException(422, "start must be before end")
    if (end - start).days > MAX_RANGE_DAYS:
        raise HTTPException(422, f"range limited to {MAX_RANGE_DAYS} days (candle history)")
    return start, end


async def _estimate(session, auth, body: BacktestIn) -> tuple[Strategy, dict]:
    strategy = await session.get(Strategy, body.strategy_id)
    if strategy is None or strategy.user_id != auth.user_id:
        raise HTTPException(404, "strategy not found")
    start, end = _resolve_range(body)
    dates = rebalance_dates(start, end, strategy.params.get("cadence", "weekly"))
    mode = os.environ.get("ENGINE_MODE", "stub")
    cost = estimate_cost(len(strategy.params["tickers"]), len(dates), mode)
    return strategy, {
        "engine_runs": len(strategy.params["tickers"]) * len(dates),
        "estimated_cost_usd": cost,
        "ceiling_usd": _ceiling(),
        "over_ceiling": cost > _ceiling(),
        "start": start.isoformat(),
        "end": end.isoformat(),
        "mode": mode,
    }


@router.post("/backtests/estimate")
async def backtest_estimate(body: BacktestIn, auth: Auth, session: TenantSession):
    _, estimate = await _estimate(session, auth, body)
    return estimate


@router.post("/backtests", status_code=202)
async def create_backtest(
    body: BacktestIn, request: Request, auth: Auth, session: TenantSession
):
    strategy, estimate = await _estimate(session, auth, body)
    if estimate["over_ceiling"]:
        raise HTTPException(
            422,
            f"estimated cost ${estimate['estimated_cost_usd']} exceeds the "
            f"${estimate['ceiling_usd']} backtest ceiling — narrow the range, "
            "cadence, or ticker set",
        )
    if not body.confirm_cost:
        raise HTTPException(
            422, "cost estimate must be confirmed (confirm_cost=true)"
        )
    backtest = Backtest(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        strategy_id=strategy.id,
        params={
            **strategy.params,
            "start": estimate["start"],
            "end": estimate["end"],
            "strategy_name": strategy.name,
            "strategy_version": strategy.version,
        },
        estimated_cost_usd=estimate["estimated_cost_usd"],
    )
    session.add(backtest)
    await session.flush()
    await request.app.state.arq.enqueue_job(
        "run_backtest", str(backtest.id), str(auth.tenant_id)
    )
    return {"id": str(backtest.id), "status": "queued", **estimate}


def _serialize_backtest(b: Backtest, full: bool) -> dict:
    base = {
        "id": str(b.id),
        "strategy_id": str(b.strategy_id) if b.strategy_id else None,
        "strategy_name": b.params.get("strategy_name"),
        "strategy_version": b.params.get("strategy_version"),
        "params": {k: v for k, v in b.params.items()
                   if k in ("tickers", "cadence", "start", "end", "min_rating")},
        "status": b.status,
        "progress": b.progress,
        "estimated_cost_usd": float(b.estimated_cost_usd) if b.estimated_cost_usd else None,
        "actual_cost_usd": float(b.actual_cost_usd) if b.actual_cost_usd else None,
        "error": b.error,
        "created_at": b.created_at.isoformat(),
        "completed_at": b.completed_at.isoformat() if b.completed_at else None,
    }
    if full:
        base["result"] = b.result
    return base


@router.get("/backtests")
async def list_backtests(auth: Auth, session: TenantSession):
    rows = (
        (await session.execute(
            select(Backtest).where(Backtest.user_id == auth.user_id)
            .order_by(Backtest.created_at.desc()).limit(50)
        )).scalars().all()
    )
    return {"items": [_serialize_backtest(b, full=False) for b in rows]}


@router.get("/backtests/{backtest_id}")
async def get_backtest(backtest_id: uuid.UUID, auth: Auth, session: TenantSession):
    b = await session.get(Backtest, backtest_id)
    if b is None or b.user_id != auth.user_id:
        raise HTTPException(404, "backtest not found")
    return _serialize_backtest(b, full=True)
