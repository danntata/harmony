"""PS-E — the Signal Journey, composed from existing rows (no new table).

Six ordered stages — Generation → Validation → Conviction Gate → Operator →
Execution → Outcome — assembled from analysis/report, validation, operator
notes/status, orders, positions, and the signal itself. Mirrors the operator
API's get_signal_thread, but shaped as ordered stage records the Journey board
and drill-downs render directly. Materialize a table later only if measurably
slow.
"""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy import select

from .models import (
    Analysis,
    OperatorNote,
    PaperOrder,
    PaperPosition,
    Report,
    Signal,
    SignalValidation,
)

CONTESTED_GAP = float(os.environ.get("CONTESTED_CONVICTION_GAP", "0.25"))

# canonical stage order — the board's columns, left→right
STAGES = ("generation", "validation", "gate", "operator", "execution", "outcome")
STAGE_LABELS = {
    "generation": "Generation",
    "validation": "Validation",
    "gate": "Conviction Gate",
    "operator": "Operator",
    "execution": "Execution",
    "outcome": "Outcome",
}


def _num(v) -> float | None:
    return float(v) if v is not None else None


def _iso(dt) -> str | None:
    return dt.isoformat() if dt else None


def _is_contested(s: Signal, v: SignalValidation | None) -> bool:
    if s.operator_status in ("needs_review", "escalate"):
        return True
    if v is None or v.status != "validated":
        return False
    comp = v.conviction_components or {}
    harmony = comp.get("harmony_confidence")
    empirical = comp.get("vt_empirical")
    return (
        harmony is not None and empirical is not None
        and abs(float(harmony) - float(empirical)) > CONTESTED_GAP
    )


def compose_stages(
    signal: Signal,
    analysis: Analysis | None,
    report: Report | None,
    validation: SignalValidation | None,
    orders: list[PaperOrder],
    positions: list[PaperPosition],
    notes: list[OperatorNote],
) -> list[dict[str, Any]]:
    """Pure composition — deterministic from the rows, unit-testable without a
    DB. Each stage: key, label, status, at (timestamp), summary, artifact."""
    decision = (report.decision or {}) if report else {}
    stages: list[dict[str, Any]] = []

    # 1 · Generation — the agent run + its verdict. A Signal only exists once a
    # completed analysis produced a decision, so generation is done by
    # construction; a still-running analysis wouldn't have this signal yet.
    gen_status = "failed" if (analysis and analysis.status == "failed") else "done"
    stages.append({
        "key": "generation",
        "label": STAGE_LABELS["generation"],
        "status": gen_status,
        "at": _iso(analysis.completed_at if analysis else None),
        "summary": {
            "action": decision.get("action"),
            "rating": signal.rating,
            "confidence": _num(signal.confidence),
        },
        "artifact": {"kind": "analysis", "id": str(signal.analysis_id),
                     "path": f"/command-center/{signal.analysis_id}"},
    })

    # 2 · Validation — VT second opinion
    if validation is None:
        # watch signals never enqueue validation
        val_status = "skipped" if signal.direction == "watch" else "pending"
    elif validation.status in ("validated", "complete", "completed"):
        val_status = "done"
    elif validation.status in ("failed", "unavailable"):
        val_status = validation.status
    else:
        val_status = "running"
    stages.append({
        "key": "validation",
        "label": STAGE_LABELS["validation"],
        "status": val_status,
        "at": _iso(validation.completed_at if validation else None),
        "summary": None if validation is None else {
            "win_rate": _num(validation.win_rate),
            "expectancy": _num(validation.expectancy),
            "max_drawdown_pct": _num(validation.max_drawdown_pct),
        },
        "artifact": {"kind": "validation", "id": str(signal.id),
                     "path": f"/validation/{signal.id}"},
    })

    # 3 · Conviction Gate — the composite conviction + contested hold
    contested = _is_contested(signal, validation)
    conviction = _num(validation.conviction_score) if validation else None
    if signal.direction == "watch":
        gate_status = "skipped"
    elif contested:
        gate_status = "held"          # visually held at the gate
    elif conviction is not None:
        gate_status = "done"
    else:
        gate_status = "pending"
    stages.append({
        "key": "gate",
        "label": STAGE_LABELS["gate"],
        "status": gate_status,
        "at": _iso(validation.completed_at if validation else None),
        "summary": {"conviction_score": conviction, "contested": contested},
        "artifact": {"kind": "validation", "id": str(signal.id),
                     "path": f"/validation/{signal.id}"},
    })

    # 4 · Operator — human judgment (FIN-B)
    op = signal.operator_status
    op_status = {
        None: "pending", "approve": "done", "reject": "rejected",
        "needs_review": "held", "escalate": "held", "archive": "done",
    }.get(op, "pending")
    latest_note = notes[-1] if notes else None
    stages.append({
        "key": "operator",
        "label": STAGE_LABELS["operator"],
        "status": op_status,
        "at": _iso(latest_note.created_at if latest_note else None),
        "summary": {
            "operator_status": op,
            "note": latest_note.body if latest_note else None,
            "note_count": len(notes),
        },
        "artifact": {"kind": "idea", "id": str(signal.id), "path": "/ideas"},
    })

    # 5 · Execution — demo order/fill
    order = orders[-1] if orders else None
    if order is None:
        exec_status = "skipped" if signal.status != "active" else "pending"
    elif order.status == "filled":
        exec_status = "done"
    elif order.status == "rejected":
        exec_status = "rejected"
    else:
        exec_status = "running"
    stages.append({
        "key": "execution",
        "label": STAGE_LABELS["execution"],
        "status": exec_status,
        "at": _iso(order.created_at if order else None),
        "summary": None if order is None else {
            "status": order.status, "units": _num(order.units),
            "fill_price": _num(order.fill_price),
            "auto": order.idempotency_key.startswith("auto-"),
        },
        "artifact": {"kind": "order", "id": str(order.id) if order else None,
                     "path": "/portfolio"},
    })

    # 6 · Outcome — realized result
    if signal.outcome is not None:
        out_status = "done"
    elif signal.status in ("stopped", "expired", "triggered"):
        out_status = "done"
    else:
        out_status = "pending"
    stages.append({
        "key": "outcome",
        "label": STAGE_LABELS["outcome"],
        "status": out_status,
        "at": _iso(signal.closed_at),
        "summary": {
            "outcome": signal.outcome,
            "realized_move_pct": _num(signal.realized_move_pct),
            "alpha_vs_spy": _num(signal.alpha_vs_spy),
        },
        "artifact": {"kind": "performance", "id": None, "path": "/performance"},
    })

    return stages


def current_stage(stages: list[dict[str, Any]]) -> str:
    """The furthest-right stage that is active (running/held/pending after a
    done) — where the card sits on the board. Terminal states settle in
    Outcome; a rejection settles at its stage."""
    for st in stages:
        if st["status"] in ("rejected", "held", "failed", "unavailable"):
            return st["key"]
    # otherwise the last non-skipped, non-pending stage that has progress,
    # else the first pending one
    last_done = "generation"
    for st in stages:
        if st["status"] in ("running",):
            return st["key"]
        if st["status"] == "pending":
            return st["key"]
        if st["status"] == "done":
            last_done = st["key"]
    return last_done


async def signal_journey(session, signal_id) -> dict[str, Any] | None:
    """Fetch + compose the journey for one signal. Works for any historical
    signal (pure read across existing tables)."""
    import uuid as _uuid

    sid = signal_id if isinstance(signal_id, _uuid.UUID) else _uuid.UUID(str(signal_id))
    s = await session.get(Signal, sid)
    if s is None:
        return None
    analysis = await session.get(Analysis, s.analysis_id)
    report = (await session.execute(
        select(Report).where(Report.analysis_id == s.analysis_id)
    )).scalar_one_or_none()
    validation = (await session.execute(
        select(SignalValidation).where(SignalValidation.signal_id == sid)
    )).scalar_one_or_none()
    orders = list((await session.execute(
        select(PaperOrder).where(PaperOrder.signal_id == sid).order_by(PaperOrder.created_at)
    )).scalars())
    positions = list((await session.execute(
        select(PaperPosition).where(PaperPosition.signal_id == sid)
    )).scalars())
    notes = list((await session.execute(
        select(OperatorNote).where(OperatorNote.signal_id == sid).order_by(OperatorNote.created_at)
    )).scalars())

    stages = compose_stages(s, analysis, report, validation, orders, positions, notes)
    return {
        "signal": {
            "id": str(s.id), "ticker": s.ticker, "asset_class": s.asset_class,
            "timeframe": s.timeframe, "direction": s.direction, "rating": s.rating,
            "status": s.status, "operator_status": s.operator_status,
            "scan_id": str(analysis.scan_id) if analysis and analysis.scan_id else None,
            "created_at": _iso(s.created_at),
        },
        "stages": stages,
        "current_stage": current_stage(stages),
    }
