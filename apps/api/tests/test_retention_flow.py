"""PS-F — reasoning compaction: old agent.reasoning deltas are collected while
agent.completed summaries, decision.final, and the persisted Report survive, so
the report still renders and a summary-level replay stays coherent.
"""

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — needs Postgres", allow_module_level=True)

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from harmony_core.models import Analysis, AnalysisEvent, Report
from harmony_core.retention import compact_reasoning

DB = os.environ.get(
    "MIGRATIONS_DATABASE_URL",
    "postgresql+asyncpg://harmony:harmony_dev@localhost:5432/harmony",
)
TENANT = uuid.uuid4()
OLD = datetime.now(timezone.utc) - timedelta(days=60)
RECENT = datetime.now(timezone.utc) - timedelta(days=1)


async def _run():
    engine = create_async_engine(DB)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as session:
        trans = await session.begin()
        try:
            aid = uuid.uuid4()
            session.add(Analysis(id=aid, tenant_id=TENANT, ticker="XAUUSD",
                                 asset_class="metal", trade_date=OLD.date(),
                                 timeframe="4h", status="completed"))
            session.add(Report(id=uuid.uuid4(), analysis_id=aid, tenant_id=TENANT,
                               ticker="XAUUSD", trade_date=OLD.date(),
                               sections={"technical": "…"}, decision={"action": "buy"}))
            seq = 0
            def ev(etype, at):
                nonlocal seq
                seq += 1
                return AnalysisEvent(analysis_id=aid, seq=seq, tenant_id=TENANT,
                                     event_type=etype, payload={}, created_at=at)
            # old reasoning deltas (compactable) + old summaries (kept) + recent delta
            session.add_all([
                ev("agent.reasoning", OLD), ev("agent.reasoning", OLD),
                ev("agent.reasoning", OLD),
                ev("agent.completed", OLD), ev("decision.final", OLD),
                ev("analysis.completed", OLD),
                ev("agent.reasoning", RECENT),  # within window — must survive
            ])
            await session.flush()

            removed = await compact_reasoning(session, days=30)
            assert removed == 3, f"expected 3 old reasoning deltas dropped, got {removed}"

            remaining = {(e.event_type) for e in (await session.execute(
                select(AnalysisEvent).where(AnalysisEvent.analysis_id == aid)
            )).scalars()}
            # summaries + decision + lifecycle survive; a recent reasoning delta too
            assert "agent.completed" in remaining
            assert "decision.final" in remaining
            assert "analysis.completed" in remaining
            assert "agent.reasoning" in remaining  # the recent one

            counts = {}
            for e in (await session.execute(
                select(AnalysisEvent).where(AnalysisEvent.analysis_id == aid)
            )).scalars():
                counts[e.event_type] = counts.get(e.event_type, 0) + 1
            assert counts["agent.reasoning"] == 1  # only the recent survived

            # the report is untouched — it still renders
            report = (await session.execute(
                select(Report).where(Report.analysis_id == aid)
            )).scalar_one()
            assert report.decision["action"] == "buy"
        finally:
            await trans.rollback()
    await engine.dispose()


def test_compaction_drops_old_reasoning_keeps_summaries_and_report():
    asyncio.run(_run())


def test_compaction_is_a_noop_when_disabled():
    async def go():
        engine = create_async_engine(DB)
        Session = async_sessionmaker(engine, expire_on_commit=False)
        async with Session() as session:
            trans = await session.begin()
            try:
                assert await compact_reasoning(session, days=0) == 0
            finally:
                await trans.rollback()
        await engine.dispose()
    asyncio.run(go())
