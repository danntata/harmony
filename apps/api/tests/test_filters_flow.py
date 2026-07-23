"""PS-D — the shared filter grammar, fixture-tested against real Postgres.

Seeds a spread of signals (matching + deliberately-not-matching) inside a
rolled-back transaction, then asserts the flagship DoD query —
"H4 FX longs, London session, this month, conviction ≥ 0.7, validated
win-rate ≥ 55%, unexecuted" — returns exactly the right rows. JSONB/Numeric
columns mean this can't run on SQLite, so it needs the compose Postgres.
"""

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — needs Postgres", allow_module_level=True)

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from harmony_core.filters import build_signal_filters
from harmony_core.models import (
    Analysis,
    PaperOrder,
    Signal,
    SignalValidation,
)

# owner role bypasses RLS — fine for a seed-and-rollback fixture
DB = os.environ.get(
    "MIGRATIONS_DATABASE_URL",
    "postgresql+asyncpg://harmony:harmony_dev@localhost:5432/harmony",
)
NOW = datetime(2026, 7, 22, 14, 0, tzinfo=timezone.utc)
TENANT = uuid.uuid4()


def _london(hour: int) -> datetime:
    return NOW.replace(hour=hour, minute=0, second=0, microsecond=0)


async def _seed(session):
    """Insert one signal (+ optional validation / paper order) per spec row.
    Returns {label: signal_id}."""
    ids: dict[str, uuid.UUID] = {}
    specs = [
        # label,      ticker,  asset,  tf,   dir,  as_of_hour, conv,  win,  executed
        ("match_eur",  "EURUSD", "fx",    "4h", "buy",  10, 0.80, 0.60, False),
        ("match_eurgbp","EURGBP","fx",    "4h", "buy",  14, 0.75, 0.58, False),
        ("wrong_tf",   "EURUSD", "fx",    "1h", "buy",  10, 0.80, 0.60, False),
        ("wrong_asset","AAPL",   "equity","4h", "buy",  10, 0.80, 0.60, False),
        ("wrong_dir",  "GBPUSD", "fx",    "4h", "sell", 10, 0.80, 0.60, False),
        ("wrong_sess", "USDJPY", "fx",    "4h", "buy",   2, 0.80, 0.60, False),
        ("low_conv",   "AUDUSD", "fx",    "4h", "buy",  10, 0.50, 0.60, False),
        ("low_win",    "NZDUSD", "fx",    "4h", "buy",  10, 0.80, 0.40, False),
        ("executed",   "USDCAD", "fx",    "4h", "buy",  10, 0.80, 0.60, True),
    ]
    for label, ticker, asset, tf, direction, hour, conv, win, executed in specs:
        analysis = Analysis(
            id=uuid.uuid4(), tenant_id=TENANT, ticker=ticker, asset_class=asset,
            trade_date=NOW.date(), timeframe=tf, status="completed",
        )
        session.add(analysis)
        await session.flush()
        sig = Signal(
            id=uuid.uuid4(), tenant_id=TENANT, analysis_id=analysis.id,
            ticker=ticker, asset_class=asset, direction=direction, timeframe=tf,
            as_of_at=_london(hour), rating=4, confidence=0.7, status="active",
            created_at=NOW - timedelta(hours=1),
        )
        session.add(sig)
        await session.flush()
        ids[label] = sig.id
        session.add(SignalValidation(
            id=uuid.uuid4(), tenant_id=TENANT, signal_id=sig.id, status="complete",
            conviction_score=conv, win_rate=win, completed_at=NOW,
        ))
        if executed:
            session.add(PaperOrder(
                id=uuid.uuid4(), tenant_id=TENANT, user_id=uuid.uuid4(),
                signal_id=sig.id, idempotency_key=uuid.uuid4().hex, broker="paper",
                instrument=ticker, direction=direction, units=1000,
            ))
    await session.flush()
    return ids


async def _flagship():
    engine = create_async_engine(DB)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as session:
        trans = await session.begin()
        try:
            ids = await _seed(session)

            params = {
                "timeframe": "h4", "asset_class": "fx", "direction": "buy",
                "created": "this_month", "session": "london",
                "conviction_gte": "0.7", "win_rate_gte": "0.55",
                "executed": "false",
            }
            b = build_signal_filters(params, NOW)
            assert b.join_validation is True
            q = select(Signal.id).where(Signal.tenant_id == TENANT)
            q = q.join(SignalValidation, SignalValidation.signal_id == Signal.id)
            q = q.where(and_(*b.conditions))
            got = {r for r in (await session.execute(q)).scalars()}

            expected = {ids["match_eur"], ids["match_eurgbp"]}
            assert got == expected, (
                f"got {got}, expected {expected} "
                f"(labels: {[k for k, v in ids.items() if v in got]})"
            )
        finally:
            await trans.rollback()
    await engine.dispose()


def test_flagship_query_returns_exactly_the_matching_rows():
    asyncio.run(_flagship())


async def _multi():
    engine = create_async_engine(DB)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as session:
        trans = await session.begin()
        try:
            ids = await _seed(session)
            # executed=true isolates the single placed row
            b = build_signal_filters({"executed": "true"}, NOW)
            q = select(Signal.id).where(
                Signal.tenant_id == TENANT, and_(*b.conditions)
            )
            got = {r for r in (await session.execute(q)).scalars()}
            assert got == {ids["executed"]}

            # symbol multi returns the union
            b2 = build_signal_filters({"symbol": "aapl,usdjpy"}, NOW)
            q2 = select(Signal.id).where(
                Signal.tenant_id == TENANT, and_(*b2.conditions)
            )
            got2 = {r for r in (await session.execute(q2)).scalars()}
            assert got2 == {ids["wrong_asset"], ids["wrong_sess"]}
        finally:
            await trans.rollback()
    await engine.dispose()


def test_symbol_multi_and_outcome_and_executed_flag():
    asyncio.run(_multi())
