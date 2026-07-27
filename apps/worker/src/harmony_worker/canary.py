"""Production canary (release-gate improvement #3).

On an unattended VPS, silent breakage is the real failure mode: the stack
reports "Up" while nothing actually works. This runs one synthetic journey
daily and turns a broken pipeline into a notification.

It deliberately exercises the SEAMS rather than the units — database write,
worker enqueue, engine run, event stream, signal derivation — because every
one of those has broken at least once, and none of them is covered by a unit
test that runs in production.

The canary uses its own instrument so it can never be mistaken for a real
idea, and its analyses are deleted after the check so it does not accumulate.
"""

import logging
import os
import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, select

from harmony_core.models import Analysis, AnalysisEvent, Report, Signal

log = logging.getLogger("harmony.canary")

# Deliberately not a tradeable symbol: a canary row must never be mistaken for
# a real idea if one leaks onto a surface.
CANARY_TICKER = "__CANARY__"

# How long a stub run may take before we call the pipeline broken.
TIMEOUT_SECONDS = int(os.environ.get("CANARY_TIMEOUT_SECONDS", "180"))


async def _notify_failure(ctx, tenant_id, user_id, stage: str, detail: str) -> None:
    from .notify import dispatch
    from .main import _tenant_session

    await dispatch(
        ctx, _tenant_session, tenant_id, user_id,
        "analysis_failed",
        "Canary failed — the pipeline is broken",
        f"The daily canary did not complete at the “{stage}” stage. {detail}",
        {"path": "/admin", "stage": stage},
    )


async def run_canary(ctx) -> None:
    """One synthetic journey, end to end. Never raises — a canary that takes
    the worker down with it is worse than no canary."""
    import asyncio

    from harmony_core.models import Membership, Tenant

    try:
        async with ctx["db"]() as session:
            tenant_id = (await session.execute(select(Tenant.id).limit(1))).scalar_one_or_none()
            if tenant_id is None:
                log.warning("canary: no tenant; skipping")
                return
            owner = (
                await session.execute(
                    select(Membership.user_id)
                    .where(Membership.tenant_id == tenant_id)
                    .limit(1)
                )
            ).scalar_one_or_none()

        from .main import _tenant_session

        # ---- stage 1: write ------------------------------------------------
        analysis_id = uuid.uuid4()
        try:
            async with _tenant_session(ctx, tenant_id) as session:
                session.add(Analysis(
                    id=analysis_id, tenant_id=tenant_id, ticker=CANARY_TICKER,
                    asset_class="equity", trade_date=datetime.now(timezone.utc).date(),
                    timeframe="1d", status="queued", source="canary",
                ))
                await session.commit()
        except Exception as exc:  # noqa: BLE001
            log.exception("canary: database write failed")
            if owner:
                await _notify_failure(ctx, tenant_id, owner, "database write", str(exc)[:200])
            return

        # ---- stage 2: enqueue + run ---------------------------------------
        await ctx["arq_pool"].enqueue_job("run_analysis", str(analysis_id), str(tenant_id))

        deadline = asyncio.get_event_loop().time() + TIMEOUT_SECONDS
        status = "queued"
        while asyncio.get_event_loop().time() < deadline:
            await asyncio.sleep(5)
            async with _tenant_session(ctx, tenant_id) as session:
                row = await session.get(Analysis, analysis_id)
                status = row.status if row else "missing"
            if status in ("completed", "failed", "missing"):
                break

        if status != "completed":
            log.error("canary: run did not complete (status=%s)", status)
            if owner:
                await _notify_failure(
                    ctx, tenant_id, owner, "engine run",
                    f"The run ended as “{status}” after {TIMEOUT_SECONDS}s.",
                )
            await _cleanup(ctx, tenant_id, analysis_id)
            return

        # ---- stage 3: the artefacts the pipeline is supposed to leave ------
        async with _tenant_session(ctx, tenant_id) as session:
            events = (await session.execute(
                select(AnalysisEvent).where(AnalysisEvent.analysis_id == analysis_id)
            )).scalars().all()
            report = (await session.execute(
                select(Report).where(Report.analysis_id == analysis_id)
            )).scalar_one_or_none()

        missing = []
        if not events:
            missing.append("no stream events were persisted")
        if report is None:
            missing.append("no report was written")

        if missing:
            log.error("canary: incomplete journey — %s", "; ".join(missing))
            if owner:
                await _notify_failure(
                    ctx, tenant_id, owner, "artefacts", "; ".join(missing) + ".",
                )
        else:
            log.info("canary: ok — %d events, report written", len(events))

        await _cleanup(ctx, tenant_id, analysis_id)

    except Exception:  # noqa: BLE001 — the canary must never kill the worker
        log.exception("canary: unexpected failure")


async def _cleanup(ctx, tenant_id, analysis_id) -> None:
    """Canary rows never accumulate: the analysis cascade removes its own
    events, report and any derived signal."""
    from .main import _tenant_session

    try:
        async with _tenant_session(ctx, tenant_id) as session:
            await session.execute(delete(Signal).where(Signal.analysis_id == analysis_id))
            await session.execute(delete(Analysis).where(Analysis.id == analysis_id))
            await session.commit()
    except Exception:  # noqa: BLE001
        log.warning("canary: cleanup failed for %s", analysis_id)
