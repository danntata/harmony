"""Operator API domain logic (FIN-B) — transport-free by design.

Every function here takes plain arguments and returns JSON-ready dicts, so
the MCP server today (and REST/WS facades tomorrow) stay thin adapters over
the same logic. Harmony's DB remains the single source of truth; RLS scopes
everything to OPERATOR_TENANT_ID.

Hard boundary: there is NO order-placing function in this module — the
execution path is exclusively Harmony's audited two-tap flow. A release-gate
test asserts the MCP tool surface's shape.
"""

import os
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, text

from harmony_core.db import make_engine, make_session_factory
from harmony_core.models import (
    Analysis,
    AnalysisEvent,
    Notification,
    OperatorNote,
    PaperOrder,
    PaperPosition,
    Report,
    Signal,
    SignalValidation,
)

OPERATOR_TENANT_ID = uuid.UUID(
    os.environ.get("OPERATOR_TENANT_ID", "00000000-0000-0000-0000-000000000001")
)
OPERATOR_STATUSES = ("approve", "reject", "needs_review", "escalate", "archive")
# a contested signal: quant desk and AI fund disagree materially
CONTESTED_GAP = float(os.environ.get("CONTESTED_CONVICTION_GAP", "0.25"))

_engine = None
_factory = None


def _get_factory():
    global _engine, _factory
    if _factory is None:
        _engine = make_engine()
        _factory = make_session_factory(_engine)
    return _factory


class tenant_session:
    """Async context manager: session with the operator tenant's RLS GUC.

    Bound to ONE explicit connection: a factory session swaps pooled
    connections at commit boundaries and the session-scoped GUC doesn't
    follow it (RLS then rejects writes under load). GUC scrubbed on exit."""

    async def __aenter__(self):
        from sqlalchemy.ext.asyncio import AsyncSession

        _get_factory()  # ensures the engine exists
        self._conn = await _engine.connect()
        self._session = AsyncSession(bind=self._conn, expire_on_commit=False)
        await self._session.execute(
            text("SELECT set_config('app.tenant_id', :tid, false)"),
            {"tid": str(OPERATOR_TENANT_ID)},
        )
        return self._session

    async def __aexit__(self, *exc):
        try:
            if exc[0] is None:
                try:
                    await self._conn.execute(
                        text("SELECT set_config('app.tenant_id', '', false)")
                    )
                except Exception:  # noqa: BLE001 — conn may be dead
                    pass
            await self._session.close()
        finally:
            await self._conn.close()
        return False


def _num(v):
    return float(v) if v is not None else None


def _signal_dict(s: Signal) -> dict:
    return {
        "id": str(s.id), "ticker": s.ticker, "asset_class": s.asset_class,
        "timeframe": s.timeframe, "direction": s.direction, "rating": s.rating,
        "confidence": _num(s.confidence),
        "entry_low": _num(s.entry_low), "entry_high": _num(s.entry_high),
        "stop_loss": _num(s.stop_loss), "take_profit": _num(s.take_profit),
        "status": s.status, "outcome": s.outcome,
        "operator_status": s.operator_status,
        "realized_move_pct": _num(s.realized_move_pct),
        "alpha_vs_spy": _num(s.alpha_vs_spy),
        "created_at": s.created_at.isoformat(),
        "expires_at": s.expires_at.isoformat() if s.expires_at else None,
    }


def _validation_dict(v: SignalValidation | None) -> dict | None:
    if v is None:
        return None
    return {
        "status": v.status, "conviction_score": _num(v.conviction_score),
        "components": v.conviction_components, "formula_version": v.formula_version,
        "win_rate": _num(v.win_rate), "expectancy": _num(v.expectancy),
        "max_drawdown_pct": _num(v.max_drawdown_pct),
        "mc_confidence": _num(v.mc_confidence),
        "cache_hit": v.cache_hit, "vt_run_id": v.vt_run_id,
        "error": v.error,
    }


def _is_contested(s: Signal, v: SignalValidation | None) -> bool:
    if s.operator_status in ("needs_review", "escalate"):
        return True
    if v is None or v.status != "validated":
        return False
    comp = v.conviction_components or {}
    harmony = comp.get("harmony_confidence")
    empirical = comp.get("vt_empirical")
    return (harmony is not None and empirical is not None
            and abs(float(harmony) - float(empirical)) > CONTESTED_GAP)


async def list_signals(status: str = "active", ticker: str | None = None,
                       limit: int = 50) -> dict:
    async with tenant_session() as session:
        query = select(Signal).order_by(Signal.created_at.desc()).limit(min(limit, 200))
        if ticker:
            query = query.where(Signal.ticker == ticker.upper().strip())
        if status == "active":
            query = query.where(Signal.status == "active")
        elif status == "closed":
            query = query.where(Signal.status != "active")
        rows = (await session.execute(query)).scalars().all()
        validations = {
            v.signal_id: v for v in (
                await session.execute(
                    select(SignalValidation).where(
                        SignalValidation.signal_id.in_([s.id for s in rows])
                    )
                )
            ).scalars()
        } if rows else {}
        items = []
        for s in rows:
            v = validations.get(s.id)
            if status == "contested" and not _is_contested(s, v):
                continue
            items.append(_signal_dict(s) | {"validation": _validation_dict(v),
                                            "contested": _is_contested(s, v)})
        return {"items": items, "filter": status}


async def get_signal_thread(signal_id: str) -> dict:
    """Full lifecycle thread: thesis → validation → orders → fills → notes."""
    sid = uuid.UUID(signal_id)
    async with tenant_session() as session:
        s = await session.get(Signal, sid)
        if s is None:
            return {"error": "signal not found"}
        v = (await session.execute(
            select(SignalValidation).where(SignalValidation.signal_id == sid)
        )).scalar_one_or_none()
        orders = (await session.execute(
            select(PaperOrder).where(PaperOrder.signal_id == sid)
            .order_by(PaperOrder.created_at)
        )).scalars().all()
        positions = (await session.execute(
            select(PaperPosition).where(PaperPosition.signal_id == sid)
        )).scalars().all()
        notes = (await session.execute(
            select(OperatorNote).where(OperatorNote.signal_id == sid)
            .order_by(OperatorNote.created_at)
        )).scalars().all()
        report = (await session.execute(
            select(Report).where(Report.analysis_id == s.analysis_id)
        )).scalar_one_or_none()
        return {
            "signal": _signal_dict(s),
            "thesis": (report.decision or {}) if report else {},
            "validation": _validation_dict(v),
            "orders": [{
                "id": str(o.id), "status": o.status, "units": _num(o.units),
                "fill_price": _num(o.fill_price), "broker_txn_id": o.broker_txn_id,
                "created_at": o.created_at.isoformat(),
                "auto": o.idempotency_key.startswith("auto-"),
            } for o in orders],
            "positions": [{
                "id": str(p.id), "status": p.status,
                "entry_price": _num(p.entry_price),
                "close_price": _num(p.close_price), "close_reason": p.close_reason,
                "realized_pnl": _num(p.realized_pnl),
                "unrealized_pnl": _num(p.unrealized_pnl),
            } for p in positions],
            "operator_notes": [{
                "author": n.author, "kind": n.kind, "body": n.body,
                "created_at": n.created_at.isoformat(),
            } for n in notes],
        }


async def explain_signal(signal_id: str) -> dict:
    """Structured per-lens breakdown, shaped for Fincept panels."""
    sid = uuid.UUID(signal_id)
    async with tenant_session() as session:
        s = await session.get(Signal, sid)
        if s is None:
            return {"error": "signal not found"}
        report = (await session.execute(
            select(Report).where(Report.analysis_id == s.analysis_id)
        )).scalar_one_or_none()
        v = (await session.execute(
            select(SignalValidation).where(SignalValidation.signal_id == sid)
        )).scalar_one_or_none()
        sections = (report.sections or {}) if report else {}
        decision = (report.decision or {}) if report else {}
        return {
            "signal": _signal_dict(s),
            "lenses": {
                "technical": sections.get("technical"),
                "fundamental": sections.get("fundamentals"),
                "news": sections.get("news"),
                "sentiment": sections.get("sentiment"),
                "risk": sections.get("risk"),
            },
            "debate": sections.get("debate"),
            "decision": {
                "action": decision.get("action"), "rating": decision.get("rating"),
                "confidence": decision.get("confidence"),
                "thesis_summary": decision.get("thesis_summary"),
                "key_risks": decision.get("key_risks"),
                "horizon": decision.get("horizon"),
            },
            "validation": _validation_dict(v),
        }


async def compare_signals(symbol: str, limit: int = 12) -> dict:
    """Same instrument across time — conviction evolution."""
    async with tenant_session() as session:
        rows = (await session.execute(
            select(Signal).where(Signal.ticker == symbol.upper().strip())
            .order_by(Signal.created_at.desc()).limit(min(limit, 50))
        )).scalars().all()
        validations = {
            v.signal_id: v for v in (
                await session.execute(
                    select(SignalValidation).where(
                        SignalValidation.signal_id.in_([s.id for s in rows])
                    )
                )
            ).scalars()
        } if rows else {}
        return {"symbol": symbol.upper(), "timeline": [
            {
                "id": str(s.id), "created_at": s.created_at.isoformat(),
                "timeframe": s.timeframe, "direction": s.direction,
                "rating": s.rating, "confidence": _num(s.confidence),
                "conviction_score": _num(validations[s.id].conviction_score)
                if s.id in validations else None,
                "status": s.status, "outcome": s.outcome,
                "operator_status": s.operator_status,
            } for s in rows
        ]}


async def get_signal_provenance(signal_id: str) -> dict:
    """The generation graph: which agents/debate/validation produced each
    conclusion — node/edge lists Fincept can render as a graph."""
    sid = uuid.UUID(signal_id)
    async with tenant_session() as session:
        s = await session.get(Signal, sid)
        if s is None:
            return {"error": "signal not found"}
        events = (await session.execute(
            select(AnalysisEvent).where(AnalysisEvent.analysis_id == s.analysis_id)
            .order_by(AnalysisEvent.seq)
        )).scalars().all()
        v = (await session.execute(
            select(SignalValidation).where(SignalValidation.signal_id == sid)
        )).scalar_one_or_none()

        nodes, edges = [], []
        last_agent = None
        for e in events:
            if e.event_type == "agent.completed":
                agent = (e.payload or {}).get("agent", "agent")
                node_id = f"agent:{agent}:{e.seq}"
                nodes.append({"id": node_id, "type": "agent", "label": agent,
                              "seq": e.seq})
                if last_agent:
                    edges.append({"from": last_agent, "to": node_id})
                last_agent = node_id
            elif e.event_type == "decision.final":
                nodes.append({"id": "decision", "type": "decision",
                              "label": "PM decision", "seq": e.seq,
                              "rating": (e.payload or {}).get("rating")})
                if last_agent:
                    edges.append({"from": last_agent, "to": "decision"})
        nodes.append({"id": "signal", "type": "signal", "label": s.ticker})
        edges.append({"from": "decision", "to": "signal"})
        if v is not None:
            nodes.append({"id": "validation", "type": "validation",
                          "label": f"VT backtest ({v.status})",
                          "conviction": _num(v.conviction_score)})
            edges.append({"from": "signal", "to": "validation"})
        return {"signal_id": signal_id, "nodes": nodes, "edges": edges}


async def get_report(ticker: str) -> dict:
    async with tenant_session() as session:
        report = (await session.execute(
            select(Report).where(Report.ticker == ticker.upper().strip())
            .order_by(Report.created_at.desc()).limit(1)
        )).scalar_one_or_none()
        if report is None:
            return {"error": "no report for this ticker"}
        return {"ticker": report.ticker,
                "trade_date": report.trade_date.isoformat(),
                "decision": report.decision, "sections": report.sections}


async def get_demo_positions() -> dict:
    async with tenant_session() as session:
        rows = (await session.execute(
            select(PaperPosition).order_by(PaperPosition.opened_at.desc()).limit(100)
        )).scalars().all()
        return {"items": [{
            "id": str(p.id), "instrument": p.instrument, "direction": p.direction,
            "units": _num(p.units), "entry_price": _num(p.entry_price),
            "status": p.status, "realized_pnl": _num(p.realized_pnl),
            "unrealized_pnl": _num(p.unrealized_pnl),
            "close_reason": p.close_reason,
            "signal_id": str(p.signal_id) if p.signal_id else None,
        } for p in rows]}


async def get_performance(cohort: str | None = None) -> dict:
    from sqlalchemy import case, func

    async with tenant_session() as session:
        query = (
            select(
                PaperPosition.instrument,
                func.count().label("trades"),
                func.sum(case((PaperPosition.realized_pnl > 0, 1), else_=0)).label("wins"),
                func.sum(PaperPosition.realized_pnl).label("pnl"),
            )
            .where(PaperPosition.status == "closed")
            .group_by(PaperPosition.instrument)
        )
        if cohort:
            query = query.where(PaperPosition.instrument == cohort.upper().strip())
        rows = (await session.execute(query)).all()
        return {"cohorts": [{
            "instrument": r.instrument, "execution": "paper",
            "trades": int(r.trades),
            "win_rate": round(int(r.wins or 0) / int(r.trades), 4) if r.trades else None,
            "realized_pnl": round(float(r.pnl or 0), 2),
        } for r in rows]}


# ── writes: judgment, never execution ────────────────────────────────────


async def trigger_analysis(symbol: str, timeframe: str = "1d",
                           redis=None) -> dict:
    """Fire-and-forget: create the run and ack with a task id in <2s. The
    result is retrieved later via list_signals/get_signal_thread. Reuses the
    tenant's concurrency guard."""
    symbol = symbol.upper().strip()
    if timeframe not in ("15m", "1h", "4h", "1d"):
        return {"error": f"unsupported timeframe '{timeframe}'"}
    cap = int(os.environ.get("TENANT_CONCURRENT_ANALYSES", "3"))
    async with tenant_session() as session:
        running = (await session.execute(
            select(Analysis).where(Analysis.status.in_(("queued", "running")))
        )).scalars().all()
        if len(running) >= cap:
            return {"error": f"tenant concurrency cap reached ({cap} running)"}
        analysis = Analysis(
            tenant_id=OPERATOR_TENANT_ID, ticker=symbol,
            trade_date=datetime.now(timezone.utc).date(),
            status="queued", timeframe=timeframe, source="manual",
        )
        session.add(analysis)
        await session.commit()
        task_id = str(analysis.id)
    if redis is not None:
        from arq.connections import ArqRedis
        pool = ArqRedis(pool_or_conn=redis.connection_pool)
        await pool.enqueue_job("run_analysis", task_id, str(OPERATOR_TENANT_ID))
    return {"task_id": task_id, "status": "queued",
            "note": "poll get_signal_thread / list_signals for the outcome"}


async def set_signal_status(signal_id: str, status: str,
                            author: str = "operator") -> dict:
    if status not in OPERATOR_STATUSES:
        return {"error": f"status must be one of {OPERATOR_STATUSES}"}
    sid = uuid.UUID(signal_id)
    async with tenant_session() as session:
        s = await session.get(Signal, sid)
        if s is None:
            return {"error": "signal not found"}
        previous = s.operator_status
        s.operator_status = status
        session.add(OperatorNote(
            tenant_id=OPERATOR_TENANT_ID, signal_id=sid, author=author,
            kind="status_change",
            body=f"operator status: {previous or 'unset'} → {status}",
        ))
        # surface in the requesting user's notification thread (signals have
        # no owner; the analysis that produced them may)
        analysis = await session.get(Analysis, s.analysis_id)
        if analysis is not None and analysis.user_id is not None:
            session.add(Notification(
                tenant_id=OPERATOR_TENANT_ID, user_id=analysis.user_id,
                notif_type="signal",
                title=f"{s.ticker}: operator marked {status}",
                body=f"Operator changed judgment from {previous or 'unset'} "
                     f"to {status}.",
                data={"signal_id": signal_id, "path": "/ideas"},
            ))
        await session.commit()
        return {"signal_id": signal_id, "operator_status": status,
                "automation_excluded": status == "reject"}


async def attach_operator_note(signal_id: str, note: str,
                               author: str = "operator") -> dict:
    if not note or len(note) > 4000:
        return {"error": "note must be 1–4000 characters"}
    sid = uuid.UUID(signal_id)
    async with tenant_session() as session:
        s = await session.get(Signal, sid)
        if s is None:
            return {"error": "signal not found"}
        row = OperatorNote(
            tenant_id=OPERATOR_TENANT_ID, signal_id=sid, author=author,
            kind="note", body=note,
        )
        session.add(row)
        await session.commit()
        return {"signal_id": signal_id, "note_id": str(row.id),
                "created_at": row.created_at.isoformat()}
