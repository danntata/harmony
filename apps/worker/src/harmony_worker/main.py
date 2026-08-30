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
from harmony_core.failures import classify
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
    from arq import create_pool

    ctx["engine"] = make_engine()
    ctx["db"] = make_session_factory(ctx["engine"])
    ctx["redis"] = aioredis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    ctx["arq_pool"] = await create_pool(RedisSettings.from_dsn(os.environ["REDIS_URL"]))


async def shutdown(ctx):
    await ctx["arq_pool"].aclose()
    await ctx["redis"].aclose()
    await ctx["engine"].dispose()


def _tenant_session(ctx, tenant_id: uuid.UUID):
    """Session context manager pre-configured for RLS (analyses tables are FORCEd).

    The session is bound to ONE explicit connection for its whole life. A
    plain sessionmaker session releases its connection at every commit and
    lazily checks out another for the next statement — under pool pressure
    that new connection has no app.tenant_id GUC and RLS rejects the write
    (bit us for real: quota rows failing mid-run only under full-suite load).
    The GUC is scrubbed on exit so no tenant state bleeds back into the pool."""

    class _Scoped:
        async def __aenter__(self):
            from sqlalchemy.ext.asyncio import AsyncSession

            self._conn = await ctx["engine"].connect()
            self.session = AsyncSession(bind=self._conn, expire_on_commit=False)
            await self.session.execute(
                text("SELECT set_config('app.tenant_id', :tid, false)"),
                {"tid": str(tenant_id)},
            )
            return self.session

        async def __aexit__(self, *exc):
            try:
                if exc[0] is None:
                    try:
                        await self._conn.execute(
                            text("SELECT set_config('app.tenant_id', '', false)")
                        )
                    except Exception:  # noqa: BLE001 — conn may be dead
                        pass
                await self.session.close()
            finally:
                await self._conn.close()
            return False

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
        asset_class = analysis.asset_class
        owner_id = analysis.user_id
        timeframe = analysis.timeframe or "1d"
        as_of_at = analysis.as_of_at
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
            "asset_class": analysis.asset_class,
        }
        # FX-B: intraday runs default to 1 debate round (latency/cost) unless
        # the user explicitly chose a depth; timeframe/as_of flow to the engine
        from harmony_core.timeframes import DEFAULT_DEBATE_ROUNDS

        if "max_debate_rounds" not in (analysis.config_snapshot or {}):
            run_config["max_debate_rounds"] = DEFAULT_DEBATE_ROUNDS.get(
                timeframe, run_config.get("max_debate_rounds", 2)
            )
        run_config["timeframe"] = timeframe
        run_config["as_of"] = as_of_at.isoformat() if as_of_at else ""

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
                asset_class=asset_class,
                trade_date=trade_date,
                sections=report.sections,
                decision=report.decision,
            )
            session.add(report_row)
            await session.flush()
            # Conviction verdicts become trade ideas (docs/07 module 4)
            from harmony_core.signals import create_signal_from_report

            signal = await create_signal_from_report(
                session, ctx["redis"], report_row,
                timeframe=timeframe, as_of_at=as_of_at,
            )
            await session.commit()
            # PS-D: alert on presets this fresh signal already matches (presets
            # with VT thresholds fire later, post-validation — dedup guards it).
            # Must never break the pipeline — absorb any failure.
            if signal is not None:
                try:
                    from .preset_alerts import evaluate_preset_alerts

                    await evaluate_preset_alerts(ctx, tid, signal.id)
                except Exception:  # noqa: BLE001 — alerting is best-effort
                    log.exception("preset-alert eval failed for signal %s", signal.id)
            # VT-A: every executable signal gets a second opinion on the
            # dedicated low-priority validation queue — unless the tenant's
            # daily validation quota is spent (backtests are compute-heavy;
            # enforced pre-enqueue, surfaced as an unavailable row)
            if signal is not None and signal.direction != "watch":
                from datetime import date as _date

                from harmony_core.models import SignalValidation

                from .validation import VALIDATION_QUEUE

                quota = int(os.environ.get("VALIDATIONS_PER_TENANT_PER_DAY", "50"))
                qkey = f"vtquota:{tenant_id}:{_date.today().isoformat()}"
                used = await ctx["redis"].incr(qkey)
                if used == 1:
                    await ctx["redis"].expire(qkey, 172800)  # 2 days, self-cleaning
                if used > quota:
                    session.add(SignalValidation(
                        tenant_id=tid, signal_id=signal.id, status="unavailable",
                        error=f"tenant daily validation quota exceeded ({quota}/day)",
                    ))
                    await session.commit()
                    # terminal for validation purposes — automation may still look
                    await ctx["arq_pool"].enqueue_job(
                        "maybe_auto_execute", str(signal.id), tenant_id
                    )
                else:
                    await ctx["arq_pool"].enqueue_job(
                        "validate_signal", str(signal.id), tenant_id,
                        _queue_name=VALIDATION_QUEUE,
                    )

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
        # Classified, so the card can say "top up credit" rather than "engine
        # error", and so `message` never carries raw exception text to the
        # browser. `error` on the row keeps the real text for investigation —
        # that column is operator-facing, the event is user-facing.
        failure = classify(exc)
        seq += 1
        await _emit(
            ctx,
            tid,
            aid,
            seq,
            "analysis.failed",
            {
                "error_code": failure.code,
                "message": failure.message,
                "retryable": failure.retryable,
            },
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


async def notify_execution(
    ctx, tenant_id: str, user_id: str, title: str, body: str, data: dict
) -> None:
    """VT-C: execution events (order placed/filled/rejected) go through the
    FULL dispatcher — in-app + push + email, urgent (quiet-hours and
    cap-exempt) — instead of a bare in-app row. Enqueued by the API's
    confirm step so the request stays fast."""
    await dispatch(
        ctx, _tenant_session, uuid.UUID(tenant_id), uuid.UUID(user_id),
        "execution", title, body, data,
    )


AUTO_CONVICTION_THRESHOLD = float(os.environ.get("AUTO_CONVICTION_THRESHOLD", "0.65"))


async def maybe_auto_execute(ctx, signal_id: str, tenant_id: str) -> None:
    """VT-C scheduled paper execution. Runs when a signal's validation reaches
    a terminal state. Every gate re-checks here (not just at enable time):
    cohort enabled + track record + conviction + session window + per-day auto
    cap + mandate + kill switch. Idempotency key `auto-{signal_id}` makes
    placement at-most-once even if this job is redelivered mid-crash."""
    from datetime import date as _date

    from sqlalchemy import func
    from harmony_core.execution import (
        check_mandate, cohort_track_record, gate_check, in_session_window,
        make_broker, position_size_units,
    )
    from harmony_core.models import (
        AutomationCohort, ExecutionConfig, PaperOrder, PaperPosition, Signal,
        SignalValidation,
    )

    sid, tid = uuid.UUID(signal_id), uuid.UUID(tenant_id)
    # PS-D: post-validation is when VT thresholds (conviction/win-rate) exist —
    # re-check preset alerts here (dedup makes it at-most-once per signal).
    # Best-effort — must never block auto-execution.
    try:
        from .preset_alerts import evaluate_preset_alerts

        await evaluate_preset_alerts(ctx, tid, sid)
    except Exception:  # noqa: BLE001 — alerting is best-effort
        log.exception("preset-alert eval failed for signal %s", sid)

    async with _tenant_session(ctx, tid) as session:
        signal = await session.get(Signal, sid)
        if (signal is None or signal.status != "active"
                or signal.direction not in ("buy", "sell")
                or signal.stop_loss is None
                # FIN-B: an operator reject removes automation eligibility
                or signal.operator_status == "reject"):
            return
        cfg = await session.get(ExecutionConfig, tid)
        if cfg is None or not cfg.enabled or cfg.halted:
            return
        cohort = (
            await session.execute(
                select(AutomationCohort).where(
                    AutomationCohort.instrument == signal.ticker,
                    AutomationCohort.timeframe == (signal.timeframe or "1d"),
                    AutomationCohort.enabled.is_(True),
                )
            )
        ).scalar_one_or_none()
        if cohort is None or not in_session_window(cohort):
            return

        # track-record gate re-checked at every placement
        track = await cohort_track_record(
            session, signal.ticker, signal.timeframe or "1d"
        )
        thresholds = (cfg.mandate or {}).get("automation")
        if gate_check(track, thresholds):
            return

        # conviction: composite when the quant desk answered, else Harmony's own
        validation = (
            await session.execute(
                select(SignalValidation).where(SignalValidation.signal_id == sid)
            )
        ).scalar_one_or_none()
        conviction = None
        if validation is not None and validation.conviction_score is not None:
            conviction = float(validation.conviction_score)
        elif signal.confidence is not None:
            conviction = float(signal.confidence)
        if conviction is None or conviction < AUTO_CONVICTION_THRESHOLD:
            return

        # per-cohort daily auto cap
        auto_today = (
            await session.execute(
                select(func.count()).select_from(PaperOrder).where(
                    PaperOrder.instrument == signal.ticker,
                    PaperOrder.idempotency_key.like("auto-%"),
                    PaperOrder.created_at >= func.date_trunc("day", func.now()),
                )
            )
        ).scalar_one()
        if auto_today >= cohort.max_auto_per_day:
            return

        price = float(signal.price_at_signal or signal.entry_high or signal.entry_low)
        broker = make_broker({"broker": cfg.broker, "environment": "practice",
                              **({"account_ref": cfg.account_ref} if cfg.account_ref else {})})
        account = await broker.get_account()
        units = position_size_units(
            signal.ticker, price, account["balance"], float(cohort.risk_pct),
            abs(price - float(signal.stop_loss)),
        )
        if units <= 0:
            return
        if signal.direction == "sell":
            units = -units

        trades_today = (
            await session.execute(
                select(func.count()).select_from(PaperOrder).where(
                    PaperOrder.created_at >= func.date_trunc("day", func.now())
                )
            )
        ).scalar_one()
        open_exposure = (
            await session.execute(
                select(func.coalesce(
                    func.sum(PaperPosition.units * PaperPosition.entry_price), 0
                )).where(PaperPosition.status == "open")
            )
        ).scalar_one()
        denial = check_mandate(
            cfg.mandate or {}, instrument=signal.ticker, units=units,
            notional_usd=abs(units) * price,
            open_exposure_usd=float(open_exposure),
            trades_today=int(trades_today), halted=cfg.halted,
        )
        if denial:
            log.info("auto-execute denied for %s: %s", signal.ticker, denial)
            return

        owner = cohort.created_by
        if owner is None:
            analysis = await session.get(Analysis, signal.analysis_id)
            owner = analysis.user_id if analysis else None
        if owner is None:
            return  # nobody to own/audit the auto order — fail closed

        idem = f"auto-{signal_id}"
        result = await broker.place_order(
            instrument=signal.ticker, units=units, reference_price=price,
            stop_loss=float(signal.stop_loss),
            take_profit=float(signal.take_profit) if signal.take_profit else None,
            idempotency_key=idem,
        )
        order = PaperOrder(
            tenant_id=tid, user_id=owner,
            signal_id=sid, idempotency_key=idem, broker=cfg.broker,
            instrument=signal.ticker, direction=signal.direction, units=units,
            reference_price=price, stop_loss=signal.stop_loss,
            take_profit=signal.take_profit, risk_pct=cohort.risk_pct,
            status="filled" if result.status == "filled" else "rejected",
            broker_txn_id=result.broker_txn_id, fill_price=result.fill_price,
            reject_reason=result.reason,
        )
        session.add(order)
        try:
            await session.flush()
        except Exception:  # noqa: BLE001 — unique idempotency_key: already placed
            await session.rollback()
            log.info("auto-execute replay suppressed for signal %s", signal_id)
            return
        if result.status == "filled":
            session.add(PaperPosition(
                tenant_id=tid, user_id=order.user_id, signal_id=sid,
                order_id=order.id, instrument=order.instrument,
                direction=order.direction, units=order.units,
                entry_price=result.fill_price, stop_loss=order.stop_loss,
                take_profit=order.take_profit,
            ))
        await session.commit()

    side = "long" if units > 0 else "short"
    await dispatch(
        ctx, _tenant_session, tid, owner,
        "execution",
        f"AUTO: {signal.ticker} demo {side} "
        f"{'filled' if result.status == 'filled' else 'rejected'}",
        (f"Scheduled execution placed {abs(units):.0f} units at "
         f"{result.fill_price} (conviction {round(conviction * 100)}%). "
         f"One tap halts this cohort."
         if result.status == "filled" else f"Rejected: {result.reason}"),
        {"path": "/autonomy", "signal_id": signal_id,
         "cohort_instrument": signal.ticker,
         "cohort_timeframe": signal.timeframe or "1d"},
    )


async def evaluate_paper_trading(ctx) -> None:
    """Demo Portfolio lifecycle (VT-B): refresh unrealized P&L on open paper
    positions and close them on TP/SL touch, notifying the position owner
    with pip + currency P&L. Fills and stops are execution events — they
    matter more than analysis chatter."""
    from harmony_core.execution import evaluate_paper_positions
    from harmony_core.models import Tenant

    async with ctx["db"]() as session:
        tenant_ids = (await session.execute(select(Tenant.id))).scalars().all()

    for tenant_id in tenant_ids:
        async with _tenant_session(ctx, tenant_id) as session:
            events = await evaluate_paper_positions(session, ctx["redis"])
            await session.commit()
        for ev in events:
            p = ev["position"]
            side = "long" if float(p.units) > 0 else "short"
            outcome = "take-profit hit" if ev["kind"] == "tp" else "stopped out"
            sign = "+" if ev["pnl"] >= 0 else "−"
            await dispatch(
                ctx, _tenant_session, tenant_id, p.user_id,
                "execution",
                f"{p.instrument} demo {side} closed — {outcome}",
                f"Closed at {ev['close_price']} · {ev['pips']} pips · "
                f"{sign}${abs(ev['pnl']):,.2f} realized (demo account)",
                {"path": "/portfolio",
                 "signal_id": str(p.signal_id) if p.signal_id else None,
                 "position_id": str(p.id)},
            )


async def backfill_alpha(ctx) -> None:
    """Closed signals missing alpha (e.g. closed before 0008) get it computed."""
    from harmony_core.models import Signal, Tenant
    from harmony_core.signals import _set_alpha

    async with ctx["db"]() as session:
        tenant_ids = (await session.execute(select(Tenant.id))).scalars().all()
    filled = 0
    for tenant_id in tenant_ids:
        async with _tenant_session(ctx, tenant_id) as session:
            rows = (
                (await session.execute(
                    select(Signal).where(
                        Signal.status != "active", Signal.alpha_vs_spy.is_(None)
                    )
                )).scalars().all()
            )
            for signal in rows:
                await _set_alpha(ctx["redis"], signal)
                filled += 1
            await session.commit()
    log.info("alpha backfill: %d signals", filled)


async def send_daily_digest(ctx) -> None:
    """Daily AI market brief for digest opt-ins (docs/10 §10.3; tier-gating
    attaches when billing un-defers)."""
    from harmony_core.market import fear_greed, indices_overview
    from harmony_core.models import (
        Analysis, Membership, NotificationPreference, Signal, Tenant,
    )

    async with ctx["db"]() as session:
        tenant_ids = (await session.execute(select(Tenant.id))).scalars().all()

    for tenant_id in tenant_ids:
        async with _tenant_session(ctx, tenant_id) as session:
            opted = set(
                (await session.execute(
                    select(NotificationPreference.user_id).where(
                        NotificationPreference.notif_type == "digest",
                        NotificationPreference.enabled.is_(True),
                        NotificationPreference.user_id.in_(
                            select(Membership.user_id).where(
                                Membership.tenant_id == tenant_id
                            )
                        ),
                    )
                )).scalars().all()
            )
            if not opted:
                continue
            today_runs = (
                (await session.execute(
                    select(Analysis).where(
                        Analysis.status == "completed",
                        Analysis.created_at >= text("now() - interval '1 day'"),
                    )
                )).scalars().all()
            )
            top_ideas = (
                (await session.execute(
                    select(Signal).where(Signal.status == "active")
                    .order_by(Signal.confidence.desc().nulls_last()).limit(5)
                )).scalars().all()
            )
        indices = await indices_overview(ctx["redis"])
        mood = await fear_greed(ctx["redis"])
        spy = next((i for i in indices if i["ticker"] == "SPY"), {})
        idea_lines = "; ".join(
            f"{s.ticker} {s.direction.upper()} {s.rating}/5" for s in top_ideas
        ) or "none active"
        body = (
            f"Market: SPY {spy.get('day_pct', 0)}% today, mood {mood['label']} "
            f"({mood['score']}/100). Analyses completed in the last day: "
            f"{len(today_runs)}. Top ideas: {idea_lines}."
        )
        for user_id in opted:
            await dispatch(
                ctx, _tenant_session, tenant_id, user_id,
                "digest", "Your daily AI market brief", body, {"path": "/"},
            )


async def run_backtest(ctx, backtest_id: str, tenant_id: str) -> None:
    """Strategy Lab job: one engine decision per (ticker, rebalance date),
    then the portfolio simulation (harmony_core.backtest)."""
    from datetime import date

    from harmony_core.backtest import rebalance_dates, simulate
    from harmony_core.marketdata import get_candles
    from harmony_core.models import Backtest

    bid = uuid.UUID(backtest_id)
    tid = uuid.UUID(tenant_id)

    async def update(**fields):
        async with _tenant_session(ctx, tid) as session:
            row = await session.get(Backtest, bid)
            if row:
                for k, v in fields.items():
                    setattr(row, k, v)
                await session.commit()

    async with _tenant_session(ctx, tid) as session:
        backtest = await session.get(Backtest, bid)
        if backtest is None:
            return
        params = backtest.params

    await update(status="running", progress=1)
    try:
        tickers = [t.upper() for t in params["tickers"]]
        start = date.fromisoformat(params["start"])
        end = date.fromisoformat(params["end"])
        dates = rebalance_dates(start, end, params.get("cadence", "weekly"))
        rounds = int(params.get("max_debate_rounds", 1))

        mode = os.environ.get("ENGINE_MODE", "stub")
        if mode == "stub":
            # No UX pacing inside backtests — near-instant deterministic runs
            from harmony_engine.runner import StubRunner

            runner = StubRunner(speed=0.01)
        else:
            runner = get_runner()

        decisions: dict[tuple[str, str], dict] = {}
        total_cost = 0.0
        total_runs = len(tickers) * len(dates)
        done = 0
        for d in dates:
            for ticker in tickers:
                async for ev in runner.run(
                    ticker, d.isoformat(), config={"max_debate_rounds": rounds}
                ):
                    if ev.event == "decision.final":
                        decisions[(ticker, d.isoformat())] = ev.data
                    elif ev.event == "agent.completed":
                        total_cost += float(ev.data.get("cost_usd") or 0)
                done += 1
                await update(progress=min(90, int(done / total_runs * 90)))

        candles_by_ticker = {
            t: (await get_candles(ctx["redis"], t)).get("candles") or [] for t in tickers
        }
        spy = (await get_candles(ctx["redis"], "SPY")).get("candles") or []
        result = simulate(
            decisions, candles_by_ticker, spy, dates, end,
            min_rating=int(params.get("min_rating", 4)),
        )
        result["decisions"] = [
            {"ticker": t, "date": d, "rating": v.get("rating"), "action": v.get("action")}
            for (t, d), v in sorted(decisions.items(), key=lambda kv: kv[0][1])
        ]
        await update(
            status="completed", progress=100, result=result,
            actual_cost_usd=round(total_cost, 2), completed_at=utcnow(),
        )
    except Exception as exc:  # noqa: BLE001 — surface in the UI
        log.exception("backtest %s failed", backtest_id)
        await update(status="failed", error=str(exc), completed_at=utcnow())


async def purge_retained_data(ctx) -> None:
    """Per-tenant data retention (GDPR): tenants with retention_days set get
    analysis_events + notifications older than the window deleted nightly."""
    from sqlalchemy import delete as sql_delete

    from harmony_core.models import AnalysisEvent, Notification, TenantSettings

    async with ctx["db"]() as session:
        configured = (
            await session.execute(
                select(TenantSettings).where(TenantSettings.retention_days.isnot(None))
            )
        ).scalars().all()

    for settings in configured:
        cutoff = text(f"now() - interval '{int(settings.retention_days)} days'")
        async with _tenant_session(ctx, settings.tenant_id) as session:
            events = await session.execute(
                sql_delete(AnalysisEvent).where(AnalysisEvent.created_at < cutoff)
            )
            notifs = await session.execute(
                sql_delete(Notification).where(Notification.created_at < cutoff)
            )
            await session.commit()
            log.info(
                "retention purge tenant=%s: %d events, %d notifications",
                settings.tenant_id, events.rowcount, notifs.rowcount,
            )


async def compact_reasoning_events(ctx) -> None:
    """PS-F: nightly growth control — drop agent.reasoning deltas older than
    COMPACT_REASONING_DAYS across every tenant, keeping agent.completed
    summaries + decision.final so reports and a summary-level replay survive."""
    from harmony_core.models import Tenant
    from harmony_core.retention import compact_reasoning

    days = int(os.environ.get("COMPACT_REASONING_DAYS", "30"))
    if days <= 0:
        return
    async with ctx["db"]() as session:
        tenant_ids = (await session.execute(select(Tenant.id))).scalars().all()
    total = 0
    for tenant_id in tenant_ids:
        async with _tenant_session(ctx, tenant_id) as session:
            total += await compact_reasoning(session, days)
            await session.commit()
    log.info("reasoning compaction: dropped %d agent.reasoning deltas (> %dd)", total, days)


async def reap_stuck_analyses(ctx) -> None:
    """Analyses stuck 'running' after a worker crash get failed cleanly.
    (Real checkpoint resume replaces this for the real engine — Phase 1.)"""
    from harmony_core.models import Tenant

    async with ctx["db"]() as session:
        tenant_ids = (await session.execute(select(Tenant.id))).scalars().all()
    for tenant_id in tenant_ids:
        async with _tenant_session(ctx, tenant_id) as session:
            stuck = (
                await session.execute(
                    select(Analysis).where(
                        Analysis.status.in_(("queued", "running")),
                        Analysis.started_at.isnot(None),
                        Analysis.started_at < text("now() - interval '30 minutes'"),
                    )
                )
            ).scalars().all()
            for analysis in stuck:
                analysis.status = "failed"
                analysis.error = "worker lost mid-run (reaped); re-run the analysis"
                analysis.completed_at = utcnow()
            await session.commit()
            if stuck:
                log.warning("reaped %d stuck analyses (tenant %s)", len(stuck), tenant_id)




async def run_scheduled_analyses(ctx) -> None:
    """Candle-close scheduler (FX-B): every auto-analyze watchlist item fires
    exactly once per closed candle of its timeframe, respecting the 24/5 FX
    session calendar, tenant concurrency, and the unique auto-anchor index."""
    from datetime import datetime, timezone

    from sqlalchemy import func

    from harmony_core.instruments import classify
    from harmony_core.models import Tenant, Watchlist, WatchlistItem
    from harmony_core.timeframes import due_boundary

    now = datetime.now(timezone.utc)
    concurrent_cap = int(os.environ.get("TENANT_CONCURRENT_ANALYSES", "3"))

    async with ctx["db"]() as session:
        tenant_ids = (await session.execute(select(Tenant.id))).scalars().all()

    for tenant_id in tenant_ids:
        async with _tenant_session(ctx, tenant_id) as session:
            items = (
                await session.execute(
                    select(WatchlistItem, Watchlist.user_id)
                    .join(Watchlist, Watchlist.id == WatchlistItem.watchlist_id)
                    .where(WatchlistItem.auto_analyze.is_(True))
                )
            ).all()
            if not items:
                continue
            running = (
                await session.execute(
                    select(func.count()).select_from(Analysis).where(
                        Analysis.status.in_(("queued", "running"))
                    )
                )
            ).scalar_one()

            for item, user_id in items:
                asset_class = classify(item.ticker)
                boundary = due_boundary(now, item.timeframe, asset_class)
                if boundary is None:
                    continue
                if running >= concurrent_cap:
                    log.warning(
                        "scheduler: tenant %s at concurrency cap; %s %s deferred",
                        tenant_id, item.ticker, item.timeframe,
                    )
                    break
                exists = (
                    await session.execute(
                        select(Analysis.id).where(
                            Analysis.ticker == item.ticker,
                            Analysis.timeframe == item.timeframe,
                            Analysis.as_of_at == boundary,
                            Analysis.source == "auto",
                        )
                    )
                ).scalar_one_or_none()
                if exists:
                    continue
                analysis = Analysis(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    ticker=item.ticker,
                    asset_class=asset_class,
                    trade_date=boundary.date(),
                    timeframe=item.timeframe,
                    as_of_at=boundary,
                    source="auto",
                )
                session.add(analysis)
                try:
                    await session.commit()
                except Exception:  # noqa: BLE001 — unique auto-anchor: concurrent tick raced us
                    await session.rollback()
                    continue
                running += 1
                await ctx["arq_pool"].enqueue_job(
                    "run_analysis", str(analysis.id), str(tenant_id)
                )
                log.info("scheduler: %s %s @ %s enqueued",
                         item.ticker, item.timeframe, boundary.isoformat())


from .canary import run_canary  # noqa: E402  (cycle: canary imports main)


class WorkerSettings:
    functions = [
        run_analysis, evaluate_all_signals, send_daily_digest,
        backfill_alpha, run_backtest, reap_stuck_analyses, purge_retained_data,
        run_scheduled_analyses, evaluate_paper_trading, notify_execution,
        maybe_auto_execute, compact_reasoning_events, run_canary,
    ]
    cron_jobs = [
        # 21:10 UTC ≈ after US close; snapshot_portfolio upserts, so re-runs are safe
        cron(snapshot_all_portfolios, hour=21, minute=10, second=0),
        # price-alert engine: every 10 minutes
        cron(evaluate_all_signals, minute={0, 10, 20, 30, 40, 50}, second=0),
        # daily brief at 11:00 UTC ≈ US pre-market
        cron(send_daily_digest, hour=11, minute=0, second=0),
        # nightly outcome/alpha backfill
        cron(backfill_alpha, hour=22, minute=0, second=0),
        # nightly retention purge (tenants opting in)
        cron(purge_retained_data, hour=3, minute=0, second=0),
        # nightly reasoning-delta compaction (global growth control, PS-F)
        cron(compact_reasoning_events, hour=3, minute=30, second=0),
        # production canary: one synthetic journey a day, alerts on failure
        cron(run_canary, hour=6, minute=15, second=0),
        # stuck-run reaper until checkpoint resume lands (Phase 1)
        cron(reap_stuck_analyses, minute={5, 35}, second=0),
        # candle-close scheduler: a minute past each quarter hour (FX-B)
        cron(run_scheduled_analyses, minute={1, 16, 31, 46}, second=0),
        # demo-portfolio lifecycle, offset from the signal evaluator (VT-B)
        cron(evaluate_paper_trading, minute={2, 12, 22, 32, 42, 52}, second=0),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(
        os.environ.get("REDIS_URL", "redis://localhost:6379")
    )
    max_jobs = int(os.environ.get("WORKER_MAX_JOBS", "4"))
    job_timeout = 1800  # real analyses run minutes, not seconds
