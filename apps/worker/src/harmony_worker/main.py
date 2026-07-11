import json
import logging
import os
import time
import uuid

import redis.asyncio as aioredis
from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import select, text

from harmony_core.db import channel_for, make_engine, make_session_factory
from harmony_core.models import Analysis, AnalysisEvent, Report, utcnow
from harmony_engine.runner import get_runner

from .notify import dispatch

log = logging.getLogger("harmony.worker")

ANALYST_SECTIONS = ("fundamentals", "technical", "news", "sentiment")


class ReportBuilder:
    """Accumulates the event stream into the persisted report shape."""

    def __init__(self) -> None:
        self.sections: dict = {"debate": []}
        self.decision: dict = {}

    def take(self, event: str, data: dict) -> None:
        if event == "agent.completed" and data.get("agent") in ANALYST_SECTIONS:
            if data.get("summary"):
                self.sections[data["agent"]] = data["summary"]
        elif event == "debate.round":
            self.sections["debate"].append(
                {k: data.get(k) for k in ("round", "of", "bull_summary", "bear_summary")}
            )
        elif event == "debate.verdict":
            self.sections["debate_verdict"] = data.get("research_manager", {})
        elif event == "trade.proposal":
            self.sections["proposal"] = data.get("trader", {})
        elif event == "risk.assessment":
            self.sections["risk"] = data
        elif event == "decision.final":
            self.decision = data


async def startup(ctx):
    ctx["engine"] = make_engine()
    ctx["db"] = make_session_factory(ctx["engine"])
    ctx["redis"] = aioredis.from_url(os.environ["REDIS_URL"], decode_responses=True)


async def shutdown(ctx):
    await ctx["redis"].aclose()
    await ctx["engine"].dispose()


def _tenant_session(ctx, tenant_id: uuid.UUID):
    """Session context manager pre-configured for RLS (analyses tables are FORCEd)."""

    class _Scoped:
        async def __aenter__(self):
            self.session = ctx["db"]()
            await self.session.__aenter__()
            await self.session.execute(
                text("SELECT set_config('app.tenant_id', :tid, false)"),
                {"tid": str(tenant_id)},
            )
            return self.session

        async def __aexit__(self, *exc):
            return await self.session.__aexit__(*exc)

    return _Scoped()


async def _emit(ctx, tenant_id, analysis_id: uuid.UUID, seq: int, event: str, data: dict):
    # Persist first (replay source of truth), then publish for live listeners.
    async with _tenant_session(ctx, tenant_id) as session:
        session.add(
            AnalysisEvent(
                analysis_id=analysis_id,
                tenant_id=tenant_id,
                seq=seq,
                event_type=event,
                payload=data,
            )
        )
        await session.commit()
    await ctx["redis"].publish(
        channel_for(analysis_id),
        json.dumps({"seq": seq, "event": event, "data": data}, default=str),
    )


async def _set_status(ctx, tenant_id, analysis_id: uuid.UUID, **fields) -> None:
    async with _tenant_session(ctx, tenant_id) as session:
        analysis = await session.get(Analysis, analysis_id)
        if analysis:
            for key, value in fields.items():
                setattr(analysis, key, value)
            await session.commit()


async def _dispatch_watchlist_signals(
    ctx, tenant_id: uuid.UUID, analysis_id: uuid.UUID, ticker: str, decision: dict
) -> None:
    """Strong verdicts notify everyone in the tenant watching the ticker.

    (Interim trigger — the full signals engine with entry zones and lifecycle
    is TASKS.md phase 8; this keeps the 'signal' channel exercised until then.)
    """
    rating = decision.get("rating")
    if not isinstance(rating, int) or rating == 3:
        return  # only conviction calls (1,2 = sell-side; 4,5 = buy-side)
    from sqlalchemy import select

    from harmony_core.models import Watchlist, WatchlistItem

    async with _tenant_session(ctx, tenant_id) as session:
        watchers = (
            await session.execute(
                select(Watchlist.user_id)
                .join(WatchlistItem, WatchlistItem.watchlist_id == Watchlist.id)
                .where(WatchlistItem.ticker == ticker)
            )
        ).scalars().all()
    action = str(decision.get("action", "")).replace("_", " ").upper()
    confidence = round(float(decision.get("confidence", 0)) * 100)
    for user_id in set(watchers):
        await dispatch(
            ctx, _tenant_session, tenant_id, user_id,
            "signal",
            f"New {action} signal on {ticker}",
            f"Rated {rating}/5 with {confidence}% confidence — on your watchlist.",
            {"path": f"/research/{ticker}", "analysis_id": str(analysis_id)},
            template_vars={
                "ticker": ticker, "rating": rating,
                "action": action, "confidence": confidence,
            },
        )


async def run_analysis(ctx, analysis_id: str, tenant_id: str) -> None:
    aid = uuid.UUID(analysis_id)
    tid = uuid.UUID(tenant_id)
    async with _tenant_session(ctx, tid) as session:
        analysis = await session.get(Analysis, aid)
        if analysis is None:
            log.warning("analysis %s not found for tenant %s, skipping", analysis_id, tenant_id)
            return
        ticker, trade_date = analysis.ticker, analysis.trade_date
        owner_id = analysis.user_id
        # Tenant admin config first; the user's per-run snapshot (allowlisted
        # at the API) wins where both set a key (e.g. debate rounds).
        from harmony_core.models import TenantLLMConfig

        tenant_cfg = await session.get(TenantLLMConfig, tid)
        run_config = {
            **(
                {
                    "llm_provider": tenant_cfg.llm_provider,
                    "deep_think_llm": tenant_cfg.deep_think_llm,
                    "quick_think_llm": tenant_cfg.quick_think_llm,
                    "max_debate_rounds": tenant_cfg.max_debate_rounds,
                }
                if tenant_cfg
                else {}
            ),
            **(analysis.config_snapshot or {}),
        }

    await _set_status(ctx, tid, aid, status="running", started_at=utcnow())
    started = time.monotonic()
    seq = 0
    total_cost = 0.0

    report = ReportBuilder()
    try:
        runner = get_runner()
        async for ev in runner.run(ticker, trade_date.isoformat(), config=run_config):
            seq += 1
            await _emit(ctx, tid, aid, seq, ev.event, ev.data)
            report.take(ev.event, ev.data)
            if ev.event == "agent.started":
                await _set_status(ctx, tid, aid, current_node=ev.data.get("agent"))
            elif ev.event == "agent.completed":
                total_cost += float(ev.data.get("cost_usd") or 0)

        async with _tenant_session(ctx, tid) as session:
            report_row = Report(
                analysis_id=aid,
                tenant_id=tid,
                ticker=ticker,
                trade_date=trade_date,
                sections=report.sections,
                decision=report.decision,
            )
            session.add(report_row)
            await session.flush()
            # Conviction verdicts become trade ideas (docs/07 module 4)
            from harmony_core.signals import create_signal_from_report

            await create_signal_from_report(session, ctx["redis"], report_row)
            await session.commit()

        seq += 1
        await _emit(
            ctx,
            tid,
            aid,
            seq,
            "analysis.completed",
            {
                "analysis_id": analysis_id,
                "duration_ms": int((time.monotonic() - started) * 1000),
                "total_cost_usd": round(total_cost, 4),
            },
        )
        await _set_status(ctx, tid, aid, status="completed", completed_at=utcnow())

        await _dispatch_watchlist_signals(ctx, tid, aid, ticker, report.decision or {})

        if owner_id:
            decision = report.decision or {}
            rating = decision.get("rating")
            action = str(decision.get("action", "")).replace("_", " ").upper()
            summary = (
                f"Portfolio Manager rating: {action} ({rating}/5)"
                if rating
                else "Your analysis is ready."
            )
            await dispatch(
                ctx, _tenant_session, tid, owner_id,
                "analysis_complete",
                f"Your {ticker} deep-dive is ready",
                summary,
                {"path": f"/research/{ticker}", "analysis_id": analysis_id},
                template_vars={
                    "ticker": ticker,
                    "rating": rating or "",
                    "action": action,
                    "confidence": round(float(decision.get("confidence", 0)) * 100),
                },
            )
    except Exception as exc:  # noqa: BLE001 — the failure must reach the stream
        log.exception("analysis %s failed", analysis_id)
        seq += 1
        await _emit(
            ctx,
            tid,
            aid,
            seq,
            "analysis.failed",
            {"error_code": "engine_error", "message": str(exc), "retryable": False},
        )
        await _set_status(
            ctx, tid, aid, status="failed", error=str(exc), completed_at=utcnow()
        )
        if owner_id:
            await dispatch(
                ctx, _tenant_session, tid, owner_id,
                "analysis_failed",
                f"{ticker} analysis failed",
                "The run hit an error — open the Command Center for details.",
                {"path": f"/command-center/{analysis_id}", "analysis_id": analysis_id},
            )


async def snapshot_all_portfolios(ctx) -> None:
    """Nightly valuation snapshot for every portfolio (feeds performance
    curves + Sharpe). Iterates tenants so forced RLS stays satisfied."""
    from harmony_core.models import Portfolio, Tenant
    from harmony_core.valuation import snapshot_portfolio

    async with ctx["db"]() as session:  # tenants table has no RLS
        tenant_ids = (await session.execute(select(Tenant.id))).scalars().all()

    count = 0
    for tenant_id in tenant_ids:
        async with _tenant_session(ctx, tenant_id) as session:
            portfolios = (
                (await session.execute(select(Portfolio))).scalars().all()
            )
            for portfolio in portfolios:
                await snapshot_portfolio(session, ctx["redis"], portfolio)
                count += 1
            await session.commit()
    log.info("snapshotted %d portfolios across %d tenants", count, len(tenant_ids))


async def _watchers_of(ctx, tenant_id: uuid.UUID, ticker: str) -> set[uuid.UUID]:
    from harmony_core.models import Watchlist, WatchlistItem

    async with _tenant_session(ctx, tenant_id) as session:
        return set(
            (await session.execute(
                select(Watchlist.user_id)
                .join(WatchlistItem, WatchlistItem.watchlist_id == Watchlist.id)
                .where(WatchlistItem.ticker == ticker)
            )).scalars().all()
        )


ALERT_COPY = {
    "entry_zone": (
        "price_alert",
        "{ticker} entered the entry zone",
        "Now at {price} — idea entry {lo}–{hi}.",
    ),
    "stop_proximity": (
        "price_alert",
        "{ticker} is near its stop",
        "Now at {price}, within 2% of stop {stop}.",
    ),
    "closed": (
        "signal",
        "{ticker} idea {status}: {outcome}",
        "Closed at {price} — {move}% realized vs signal price.",
    ),
}


async def evaluate_all_signals(ctx) -> None:
    """Price-alert engine (docs/07 module 4): advances signal lifecycles and
    notifies watchers. Runs every 10 minutes + on-demand via the admin API."""
    from harmony_core.models import Tenant
    from harmony_core.signals import evaluate_signals

    async with ctx["db"]() as session:
        tenant_ids = (await session.execute(select(Tenant.id))).scalars().all()

    for tenant_id in tenant_ids:
        async with _tenant_session(ctx, tenant_id) as session:
            events = await evaluate_signals(session, ctx["redis"])
            await session.commit()
        for ev in events:
            s = ev["signal"]
            notif_type, title_tmpl, body_tmpl = ALERT_COPY[ev["kind"]]
            vars_ = {
                "ticker": s.ticker,
                "price": round(ev["price"], 2),
                "lo": s.entry_low, "hi": s.entry_high, "stop": s.stop_loss,
                "status": s.status, "outcome": s.outcome,
                "move": s.realized_move_pct,
            }
            for user_id in await _watchers_of(ctx, tenant_id, s.ticker):
                await dispatch(
                    ctx, _tenant_session, tenant_id, user_id,
                    notif_type,
                    title_tmpl.format(**vars_),
                    body_tmpl.format(**vars_),
                    {"path": "/ideas"},
                    template_vars={"ticker": s.ticker, "rating": s.rating,
                                   "action": s.direction.upper(),
                                   "confidence": ""},
                )


class WorkerSettings:
    functions = [run_analysis, evaluate_all_signals]
    cron_jobs = [
        # 21:10 UTC ≈ after US close; snapshot_portfolio upserts, so re-runs are safe
        cron(snapshot_all_portfolios, hour=21, minute=10),
        # price-alert engine: every 10 minutes
        cron(evaluate_all_signals, minute={0, 10, 20, 30, 40, 50}),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(
        os.environ.get("REDIS_URL", "redis://localhost:6379")
    )
    max_jobs = int(os.environ.get("WORKER_MAX_JOBS", "4"))
    job_timeout = 1800  # real analyses run minutes, not seconds
