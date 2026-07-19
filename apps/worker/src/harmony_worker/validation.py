"""VT-A validation worker: its own arq queue so heavy backtests never
compete with analysis jobs (separate concurrency cap + timeout).

Failure semantics (the DoD that matters): the VT container dying mid-run
leaves the signal untouched and the validation row `unavailable`, with a
deferred retry. Nothing else in the platform notices.
"""

import logging
import os
import uuid

import redis.asyncio as aioredis
from arq.connections import RedisSettings
from sqlalchemy import select, text

from harmony_core.db import make_engine, make_session_factory
from harmony_core.models import Signal, SignalValidation, utcnow
from harmony_core.vibetrading import (
    FORMULA_VERSION,
    VTClient,
    cache_key,
    cache_ttl_seconds,
    composite_conviction,
    parse_run_card,
    translate_signal,
)

log = logging.getLogger("harmony.validation")

VALIDATION_QUEUE = "arq:validation"
MAX_ATTEMPTS = 3
RETRY_DEFER_SECONDS = 120
POLL_INTERVAL = 5
POLL_TIMEOUT = int(os.environ.get("VT_POLL_TIMEOUT", "600"))  # running backtests take minutes
# VT's agent dies silently without a working LLM: no run row ever appears.
# If no run materializes within this window, fail fast → unavailable.
START_TIMEOUT = int(os.environ.get("VT_START_TIMEOUT", "90"))


async def startup(ctx):
    ctx["engine"] = make_engine()
    ctx["db"] = make_session_factory(ctx["engine"])
    ctx["redis"] = aioredis.from_url(os.environ["REDIS_URL"], decode_responses=True)


async def shutdown(ctx):
    await ctx["redis"].aclose()
    await ctx["engine"].dispose()


def _tenant_session(ctx, tenant_id):
    """Connection-pinned RLS session (see harmony_worker.main._tenant_session
    for the pooled-connection GUC hazard this avoids)."""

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


def _signal_dict(signal: Signal) -> dict:
    return {
        "ticker": signal.ticker,
        "timeframe": signal.timeframe or "1d",
        "direction": signal.direction,
        "entry_low": signal.entry_low,
        "entry_high": signal.entry_high,
        "stop_loss": signal.stop_loss,
        "take_profit": signal.take_profit,
        "position_size_pct": signal.position_size_pct,
    }


async def validate_signal(ctx, signal_id: str, tenant_id: str) -> None:
    import asyncio

    sid, tid = uuid.UUID(signal_id), uuid.UUID(tenant_id)

    async with _tenant_session(ctx, tid) as session:
        signal = await session.get(Signal, sid)
        if signal is None or signal.direction == "watch":
            return
        row = (
            await session.execute(
                select(SignalValidation).where(SignalValidation.signal_id == sid)
            )
        ).scalar_one_or_none()
        if row is None:
            row = SignalValidation(tenant_id=tid, signal_id=sid)
            session.add(row)
        if row.status == "validated":
            return  # idempotent re-delivery
        row.attempts = (row.attempts or 0) + 1  # fresh rows: server default not loaded
        attempts = row.attempts
        sig = _signal_dict(signal)
        harmony_confidence = (
            float(signal.confidence) if signal.confidence is not None else None
        )
        key = cache_key(sig)
        row.cache_key = key
        await session.commit()

    # ── cache: identical geometry inside one candle period = one VT run ──
    cached = await ctx["redis"].get(f"vtcache:{key}")
    if cached:
        import json

        payload = json.loads(cached)
        metrics = payload["metrics"]
        score, components = composite_conviction(harmony_confidence, metrics)
        async with _tenant_session(ctx, tid) as session:
            row = (
                await session.execute(
                    select(SignalValidation).where(SignalValidation.signal_id == sid)
                )
            ).scalar_one()
            _apply_metrics(row, metrics, payload.get("artifacts", {}))
            row.status = "validated"
            row.cache_hit = True
            row.vt_run_id = payload.get("vt_run_id")
            row.validated_against_at = utcnow()
            row.conviction_score = score
            row.conviction_components = components
            row.formula_version = FORMULA_VERSION
            row.completed_at = utcnow()
            await session.commit()
        log.info("validation cache hit for signal %s (key %s…)", sid, key[:12])
        await ctx["arq_pool"].enqueue_job(
            "maybe_auto_execute", signal_id, tenant_id, _queue_name="arq:queue"
        )
        return

    # ── live VT run ──────────────────────────────────────────────────────
    client = VTClient()
    try:
        run_id = await client.submit(translate_signal(sig))
        now = asyncio.get_event_loop().time
        start_deadline = now() + START_TIMEOUT
        deadline = now() + POLL_TIMEOUT
        while True:
            status = await client.status(run_id)
            state = str(status.get("status", "")).lower()
            if state in ("completed", "done", "success", "finished"):
                break
            if state in ("failed", "error", "cancelled"):
                raise RuntimeError(f"VT run {run_id} {state}: {status.get('reason', '')}")
            if state == "pending" and now() > start_deadline:
                raise TimeoutError(
                    f"VT attempt {run_id} produced no run within {START_TIMEOUT}s "
                    "(agent LLM not configured?)"
                )
            if now() > deadline:
                raise TimeoutError(f"VT run {run_id} exceeded {POLL_TIMEOUT}s")
            await asyncio.sleep(POLL_INTERVAL)
        card = await client.run_card(run_id)
    except Exception as exc:  # noqa: BLE001 — VT down/slow must never hurt the signal
        log.warning("validation unavailable for signal %s: %s", sid, exc)
        async with _tenant_session(ctx, tid) as session:
            row = (
                await session.execute(
                    select(SignalValidation).where(SignalValidation.signal_id == sid)
                )
            ).scalar_one()
            row.status = "unavailable"
            row.error = str(exc)[:500]
            row.completed_at = utcnow()  # terminal for THIS attempt (stats)
            await session.commit()
        if attempts < MAX_ATTEMPTS:
            await ctx["arq_pool"].enqueue_job(
                "validate_signal", signal_id, tenant_id,
                _queue_name=VALIDATION_QUEUE,
                _defer_by=RETRY_DEFER_SECONDS * attempts,
            )
        else:
            # final unavailable is terminal too: automation may proceed on
            # Harmony's own confidence (documented conviction fallback)
            await ctx["arq_pool"].enqueue_job(
                "maybe_auto_execute", signal_id, tenant_id,
                _queue_name="arq:queue",
            )
        return

    metrics = parse_run_card(card)
    score, components = composite_conviction(harmony_confidence, metrics)
    async with _tenant_session(ctx, tid) as session:
        row = (
            await session.execute(
                select(SignalValidation).where(SignalValidation.signal_id == sid)
            )
        ).scalar_one()
        _apply_metrics(row, metrics, card)
        row.status = "validated"
        row.vt_run_id = run_id
        row.conviction_score = score
        row.conviction_components = components
        row.formula_version = FORMULA_VERSION
        row.completed_at = utcnow()
        await session.commit()

    # VT-C: validation is terminal — the automation layer may now consider
    # this signal (it re-runs every gate itself, on the main queue)
    await ctx["arq_pool"].enqueue_job(
        "maybe_auto_execute", signal_id, tenant_id, _queue_name="arq:queue"
    )

    # VT-C lifecycle: signal.validated joins the notification thread when the
    # composite conviction crosses the threshold — the requester hears that
    # the quant desk seconded the idea, with a drill-through link.
    threshold = float(os.environ.get("CONVICTION_NOTIFY_THRESHOLD", "0.6"))
    if score is not None and score >= threshold:
        from harmony_core.models import Analysis

        from .notify import dispatch

        async with _tenant_session(ctx, tid) as session:
            signal = await session.get(Signal, sid)
            analysis = await session.get(Analysis, signal.analysis_id) if signal else None
        if signal is not None and analysis is not None and analysis.user_id:
            await dispatch(
                ctx, _tenant_session, tid, analysis.user_id,
                "signal",
                f"{signal.ticker} validated — conviction {round(score * 100)}%",
                f"The quant desk backtested this exact setup: composite "
                f"conviction {round(score * 100)}% (formula {FORMULA_VERSION}).",
                {"path": f"/validation/{sid}", "signal_id": str(sid)},
            )

    import json

    await ctx["redis"].set(
        f"vtcache:{key}",
        json.dumps({"metrics": metrics, "artifacts": card, "vt_run_id": run_id},
                   default=str),
        ex=cache_ttl_seconds(sig["timeframe"]),
    )
    log.info("signal %s validated (run %s, conviction %s)", sid, run_id, score)


def _apply_metrics(row: SignalValidation, metrics: dict, artifacts: dict) -> None:
    row.win_rate = metrics.get("win_rate")
    row.expectancy = metrics.get("expectancy")
    row.max_drawdown_pct = metrics.get("max_drawdown_pct")
    row.mc_confidence = metrics.get("mc_confidence")
    row.benchmark_excess = metrics.get("benchmark_excess")
    row.walk_forward = metrics.get("walk_forward")
    row.artifacts = artifacts


async def run_alpha_bench(ctx, benchmark_id: str, tenant_id: str) -> None:
    """VT-D: drive one Alpha Zoo bench/compare on the sidecar queue, mirroring
    SSE progress into the row so the UI can poll. Container death mid-bench
    leaves a clean `failed` state (DoD) — same absorb-don't-propagate
    semantics as validation."""
    from harmony_core.alphazoo import VTAlphaClient
    from harmony_core.models import AlphaBenchmark

    bid, tid = uuid.UUID(benchmark_id), uuid.UUID(tenant_id)

    async def _update(**fields):
        async with _tenant_session(ctx, tid) as session:
            row = await session.get(AlphaBenchmark, bid)
            if row is None:
                return None
            for key, value in fields.items():
                setattr(row, key, value)
            await session.commit()
            return True

    async with _tenant_session(ctx, tid) as session:
        row = await session.get(AlphaBenchmark, bid)
        if row is None or row.status in ("completed", "failed"):
            return
        kind, zoo, alpha_ids = row.kind, row.zoo, row.alpha_ids
        universe, period = row.universe, row.period

    client = VTAlphaClient()
    try:
        job_id = await client.kickoff(
            kind=kind, zoo=zoo, alpha_ids=alpha_ids,
            universe=universe, period=period,
        )
        await _update(status="running", vt_job_id=job_id)
        result_payload = None
        error_message = None
        async for event, data in client.stream(kind, job_id):
            if event == "progress" and data.get("n_total"):
                await _update(progress_done=int(data.get("n_done", 0)),
                              progress_total=int(data.get("n_total", 0)))
            elif event == "result":
                result_payload = data
            elif event == "error":
                error_message = str(data.get("message", "bench failed"))
        if error_message and result_payload is None:
            await _update(status="failed", error=error_message[:500],
                          completed_at=utcnow())
            return
        await _update(status="completed", results=result_payload,
                      completed_at=utcnow())
        log.info("alpha %s %s completed for tenant %s", kind, bid, tid)
    except Exception as exc:  # noqa: BLE001 — sidecar death = clean failed row
        log.warning("alpha bench %s failed: %s", bid, exc)
        await _update(status="failed", error=str(exc)[:500], completed_at=utcnow())


async def run_scan(ctx, scan_id: str, tenant_id: str) -> None:
    """SIH-B: strategy-first market scan (Tier 1). Fetch candles per universe
    symbol, score fit to the spec, rank. Cheap + deterministic (keyless via
    stub). Progress lands on the row; container death leaves a clean failed
    state (same absorb-don't-propagate semantics as validation/bench)."""
    from harmony_core.marketdata import get_candles
    from harmony_core.models import ScanRun, StrategySpec
    from harmony_core.scanner import match_score

    sid, tid = uuid.UUID(scan_id), uuid.UUID(tenant_id)

    async with _tenant_session(ctx, tid) as session:
        row = await session.get(ScanRun, sid)
        if row is None or row.status in ("completed", "failed"):
            return
        spec_row = await session.get(StrategySpec, row.spec_id) if row.spec_id else None
        universe = list(row.universe or [])
        spec = {
            "key_levels": spec_row.key_levels if spec_row else [],
            "applicable_classes": spec_row.applicable_classes if spec_row else [],
            "applicable_sessions": spec_row.applicable_sessions if spec_row else [],
            "direction_bias": spec_row.direction_bias if spec_row else None,
        }
        row.status = "running"
        row.progress_total = len(universe)
        await session.commit()

    try:
        results = []
        for i, ticker in enumerate(universe):
            payload = await get_candles(ctx["redis"], ticker, "1d")
            candles = payload.get("candles") or []
            m = match_score(spec, ticker, candles)
            if m["applicable"]:
                results.append({"ticker": ticker, **m})
            # checkpoint progress + partial ranking every few symbols so the UI
            # can render a live leaderboard
            if (i + 1) % 4 == 0 or i + 1 == len(universe):
                results.sort(key=lambda r: (r["score"], r["ticker"]), reverse=True)
                async with _tenant_session(ctx, tid) as session:
                    r = await session.get(ScanRun, sid)
                    if r is None:
                        return
                    r.progress_done = i + 1
                    r.results = results
                    await session.commit()

        results.sort(key=lambda r: (r["score"], r["ticker"]), reverse=True)
        async with _tenant_session(ctx, tid) as session:
            r = await session.get(ScanRun, sid)
            if r is not None:
                r.status = "completed"
                r.progress_done = len(universe)
                r.results = results
                r.completed_at = utcnow()
                await session.commit()
        log.info("scan %s ranked %d markets for tenant %s", sid, len(results), tid)
    except Exception as exc:  # noqa: BLE001 — a scan failure never harms anything else
        log.warning("scan %s failed: %s", sid, exc)
        async with _tenant_session(ctx, tid) as session:
            r = await session.get(ScanRun, sid)
            if r is not None:
                r.status = "failed"
                r.error = str(exc)[:500]
                r.completed_at = utcnow()
                await session.commit()


async def val_startup(ctx):
    from arq import create_pool

    await startup(ctx)
    ctx["arq_pool"] = await create_pool(
        RedisSettings.from_dsn(os.environ["REDIS_URL"]),
        default_queue_name=VALIDATION_QUEUE,
    )


async def val_shutdown(ctx):
    await ctx["arq_pool"].aclose()
    await shutdown(ctx)


class ValidationWorkerSettings:
    """Dedicated low-priority queue: 1 concurrent backtest, generous timeout."""

    functions = [validate_signal, run_alpha_bench, run_scan]
    queue_name = VALIDATION_QUEUE
    on_startup = val_startup
    on_shutdown = val_shutdown
    redis_settings = RedisSettings.from_dsn(
        os.environ.get("REDIS_URL", "redis://localhost:6379")
    )
    max_jobs = int(os.environ.get("VALIDATION_MAX_JOBS", "1"))
    job_timeout = 2700  # a full-zoo bench on sp500 legitimately runs ~20+ min
