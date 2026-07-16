"""VT-B: two-tap demo execution — paper accounts only (release gate).

Tap 1 (POST /ideas/{id}/execute) validates everything server-side and returns
a short-lived confirmation intent. Tap 2 (POST /execution/confirm) re-checks
mandate + kill switch and only then calls the broker adapter. paper_orders
rows exist ONLY via tap 2 — an integration test asserts no other path.
"""

import json
import secrets
import uuid

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from harmony_core.execution import (
    check_mandate,
    default_execution_config,
    make_broker,
    oanda_instrument,
    position_size_units,
)
from harmony_core.models import (
    ExecutionConfig,
    PaperOrder,
    PaperPosition,
    Signal,
    utcnow,
)

from ..deps import Auth, TenantSession

router = APIRouter(tags=["execution"])

INTENT_TTL = 120  # seconds a confirmation sheet stays valid
DEFAULT_RISK_PCT = 1.0


async def _load_config(session, auth) -> ExecutionConfig | None:
    return await session.get(ExecutionConfig, auth.tenant_id)


def _config_dict(cfg: ExecutionConfig | None) -> dict:
    if cfg is None or not cfg.enabled:
        return {}
    base = default_execution_config()
    base["broker"] = cfg.broker
    if cfg.account_ref:
        base["account_ref"] = cfg.account_ref
    return base


async def _capacity(session, mandate: dict) -> dict:
    trades_today = (
        await session.execute(
            select(func.count()).select_from(PaperOrder).where(
                PaperOrder.created_at >= func.date_trunc("day", func.now())
            )
        )
    ).scalar_one()
    open_exposure = (
        await session.execute(
            select(
                func.coalesce(
                    func.sum(PaperPosition.units * PaperPosition.entry_price), 0
                )
            ).where(PaperPosition.status == "open")
        )
    ).scalar_one()
    return {
        "trades_today": int(trades_today),
        "max_trades_per_day": mandate.get("max_trades_per_day"),
        "open_exposure_usd": float(open_exposure),
        "max_total_exposure_usd": mandate.get("max_total_exposure_usd"),
    }


@router.get("/execution/status")
async def execution_status(auth: Auth, session: TenantSession):
    cfg = await _load_config(session, auth)
    if cfg is None or not cfg.enabled:
        return {"enabled": False, "halted": False, "broker": None,
                "mandate": None, "capacity": None}
    return {
        "enabled": True,
        "halted": cfg.halted,
        "halted_at": cfg.halted_at.isoformat() if cfg.halted_at else None,
        "broker": cfg.broker,
        "account_ref": cfg.account_ref,
        "mandate": cfg.mandate,
        "capacity": await _capacity(session, cfg.mandate or {}),
    }


class ExecuteIn(BaseModel):
    risk_pct: float = Field(default=DEFAULT_RISK_PCT, gt=0, le=5)


@router.post("/ideas/{signal_id}/execute")
async def create_execute_intent(
    signal_id: uuid.UUID, body: ExecuteIn, request: Request,
    auth: Auth, session: TenantSession,
):
    """Tap 1: validate and stage — never places an order."""
    cfg = await _load_config(session, auth)
    if cfg is None or not cfg.enabled:
        raise HTTPException(409, "demo execution is not enabled for this workspace")
    signal = await session.get(Signal, signal_id)
    if signal is None:
        raise HTTPException(404, "signal not found")
    if signal.status != "active" or signal.direction not in ("buy", "sell"):
        raise HTTPException(409, "signal is not executable")
    if signal.stop_loss is None:
        raise HTTPException(409, "signal has no stop — cannot size the position")

    price = float(signal.price_at_signal or signal.entry_high or signal.entry_low)
    stop_distance = abs(price - float(signal.stop_loss))
    broker = make_broker(_config_dict(cfg))  # adapter guard runs here
    account = await broker.get_account()
    units = position_size_units(
        signal.ticker, price, account["balance"], body.risk_pct, stop_distance
    )
    if units <= 0:
        raise HTTPException(409, "position size resolves to zero units")
    if signal.direction == "sell":
        units = -units

    notional = abs(units) * price
    capacity = await _capacity(session, cfg.mandate or {})
    denial = check_mandate(
        cfg.mandate or {},
        instrument=signal.ticker, units=units, notional_usd=notional,
        open_exposure_usd=capacity["open_exposure_usd"],
        trades_today=capacity["trades_today"], halted=cfg.halted,
    )
    if denial:
        raise HTTPException(422, denial)

    intent_token = secrets.token_urlsafe(24)
    payload = {
        "tenant_id": str(auth.tenant_id), "user_id": str(auth.user_id),
        "signal_id": str(signal.id), "broker": cfg.broker,
        "instrument": signal.ticker, "direction": signal.direction,
        "units": units, "reference_price": price,
        "stop_loss": float(signal.stop_loss),
        "take_profit": float(signal.take_profit) if signal.take_profit else None,
        "risk_pct": body.risk_pct,
    }
    await request.app.state.redis.set(
        f"execintent:{intent_token}", json.dumps(payload), ex=INTENT_TTL
    )
    return {
        "intent_token": intent_token,
        "expires_in_seconds": INTENT_TTL,
        "confirmation": {
            "instrument": oanda_instrument(signal.ticker),
            "direction": signal.direction,
            "units": abs(units),
            "reference_price": price,
            "stop_loss": payload["stop_loss"],
            "take_profit": payload["take_profit"],
            "risk_pct": body.risk_pct,
            "risk_usd": round(account["balance"] * body.risk_pct / 100, 2),
            "account_balance": account["balance"],
            "broker": cfg.broker,
            "capacity": capacity,
        },
    }


class ConfirmIn(BaseModel):
    intent_token: str = Field(min_length=10, max_length=64)


@router.post("/execution/confirm", status_code=201)
async def confirm_execute(
    body: ConfirmIn, request: Request, auth: Auth, session: TenantSession
):
    """Tap 2: the only code path that creates a paper order."""
    # idempotency first: a consumed intent is gone from redis, but its order
    # row remains — replays return it instead of 404ing or double-placing
    existing = (
        await session.execute(
            select(PaperOrder).where(PaperOrder.idempotency_key == body.intent_token)
        )
    ).scalar_one_or_none()
    if existing:
        return {"order_id": str(existing.id), "status": existing.status,
                "fill_price": float(existing.fill_price) if existing.fill_price else None,
                "replayed": True}

    raw = await request.app.state.redis.get(f"execintent:{body.intent_token}")
    if not raw:
        raise HTTPException(404, "intent expired or unknown — start again")
    intent = json.loads(raw)
    if intent["user_id"] != str(auth.user_id):
        raise HTTPException(403, "intent belongs to a different user")

    cfg = await _load_config(session, auth)
    if cfg is None or not cfg.enabled:
        raise HTTPException(409, "demo execution is not enabled for this workspace")
    capacity = await _capacity(session, cfg.mandate or {})
    denial = check_mandate(
        cfg.mandate or {},
        instrument=intent["instrument"], units=intent["units"],
        notional_usd=abs(intent["units"]) * intent["reference_price"],
        open_exposure_usd=capacity["open_exposure_usd"],
        trades_today=capacity["trades_today"], halted=cfg.halted,
    )
    if denial:
        raise HTTPException(422, denial)

    broker = make_broker(_config_dict(cfg))
    result = await broker.place_order(
        instrument=intent["instrument"], units=intent["units"],
        reference_price=intent["reference_price"],
        stop_loss=intent["stop_loss"], take_profit=intent["take_profit"],
        idempotency_key=body.intent_token,
    )
    order = PaperOrder(
        tenant_id=auth.tenant_id, user_id=auth.user_id,
        signal_id=uuid.UUID(intent["signal_id"]),
        idempotency_key=body.intent_token, broker=cfg.broker,
        instrument=intent["instrument"], direction=intent["direction"],
        units=intent["units"], reference_price=intent["reference_price"],
        stop_loss=intent["stop_loss"], take_profit=intent["take_profit"],
        risk_pct=intent["risk_pct"],
        status="filled" if result.status == "filled" else "rejected",
        broker_txn_id=result.broker_txn_id,
        fill_price=result.fill_price, reject_reason=result.reason,
    )
    session.add(order)
    await session.flush()
    if result.status == "filled":
        session.add(PaperPosition(
            tenant_id=auth.tenant_id, user_id=auth.user_id,
            signal_id=order.signal_id, order_id=order.id,
            instrument=order.instrument, direction=order.direction,
            units=order.units, entry_price=result.fill_price,
            stop_loss=order.stop_loss, take_profit=order.take_profit,
        ))
    # VT-C: through the full dispatcher (in-app + push + email, urgent),
    # not a bare in-app row — the worker job owns channel routing
    side = "long" if intent["direction"] == "buy" else "short"
    await request.app.state.arq.enqueue_job(
        "notify_execution", str(auth.tenant_id), str(auth.user_id),
        f"{intent['instrument']} demo {side} "
        f"{'filled' if result.status == 'filled' else 'rejected'}",
        (f"Filled {abs(intent['units']):.0f} units at {result.fill_price}"
         f" · SL {intent['stop_loss']} · TP {intent['take_profit']}"
         if result.status == "filled"
         else f"Rejected: {result.reason}"),
        {"path": "/portfolio", "order_id": str(order.id),
         "signal_id": intent["signal_id"]},
    )
    await request.app.state.redis.delete(f"execintent:{body.intent_token}")
    return {"order_id": str(order.id), "status": order.status,
            "fill_price": float(order.fill_price) if order.fill_price else None,
            "broker_txn_id": order.broker_txn_id,
            "reject_reason": order.reject_reason}


@router.get("/execution/portfolio")
async def demo_portfolio(auth: Auth, session: TenantSession):
    """Demo Portfolio — strictly separate from Phase 6 tracked holdings."""
    open_pos = (
        await session.execute(
            select(PaperPosition).where(PaperPosition.status == "open")
            .order_by(PaperPosition.opened_at.desc())
        )
    ).scalars().all()
    closed = (
        await session.execute(
            select(PaperPosition).where(PaperPosition.status == "closed")
            .order_by(PaperPosition.closed_at.desc()).limit(100)
        )
    ).scalars().all()

    def _pos(p: PaperPosition) -> dict:
        return {
            "id": str(p.id), "instrument": p.instrument, "direction": p.direction,
            "units": float(p.units), "entry_price": float(p.entry_price),
            "stop_loss": float(p.stop_loss) if p.stop_loss else None,
            "take_profit": float(p.take_profit) if p.take_profit else None,
            "status": p.status,
            "close_price": float(p.close_price) if p.close_price else None,
            "close_reason": p.close_reason,
            "realized_pnl": float(p.realized_pnl) if p.realized_pnl is not None else None,
            "unrealized_pnl": float(p.unrealized_pnl) if p.unrealized_pnl is not None else None,
            "signal_id": str(p.signal_id) if p.signal_id else None,
            "opened_at": p.opened_at.isoformat(),
            "closed_at": p.closed_at.isoformat() if p.closed_at else None,
        }

    wins = [p for p in closed if (p.realized_pnl or 0) > 0]
    realized = sum(float(p.realized_pnl or 0) for p in closed)
    curve, cum = [], 0.0
    for p in sorted(closed, key=lambda p: p.closed_at or p.opened_at):
        cum += float(p.realized_pnl or 0)
        curve.append({"t": (p.closed_at or p.opened_at).isoformat(), "pnl": round(cum, 2)})
    return {
        "open": [_pos(p) for p in open_pos],
        "closed": [_pos(p) for p in closed],
        "summary": {
            "open_count": len(open_pos),
            "closed_count": len(closed),
            "win_rate": round(len(wins) / len(closed), 4) if closed else None,
            "realized_pnl": round(realized, 2),
            "expectancy": round(realized / len(closed), 2) if closed else None,
        },
        "equity_curve": curve,
    }


# ── VT-C: automation cohorts (track-record-gated scheduled paper trading) ──


class CohortIn(BaseModel):
    instrument: str = Field(min_length=1, max_length=20)
    timeframe: str = Field(default="1d", pattern="^(15m|1h|4h|1d)$")
    enabled: bool = False
    max_auto_per_day: int = Field(default=3, ge=1, le=20)
    risk_pct: float = Field(default=0.5, gt=0, le=2)
    window_start_h: int | None = Field(default=None, ge=0, le=23)
    window_end_h: int | None = Field(default=None, ge=0, le=23)


@router.get("/automation/cohorts")
async def list_cohorts(auth: Auth, session: TenantSession):
    """Every configured cohort + live track record + gate verdict, plus the
    thresholds in force — the autonomy dashboard's data source."""
    from harmony_core.execution import GATE_DEFAULTS, cohort_track_record, gate_check
    from harmony_core.models import AutomationCohort

    cfg = await _load_config(session, auth)
    thresholds = {**GATE_DEFAULTS, **(((cfg.mandate if cfg else {}) or {}).get("automation") or {})}
    rows = (await session.execute(select(AutomationCohort))).scalars().all()
    out = []
    for c in rows:
        track = await cohort_track_record(session, c.instrument, c.timeframe)
        denial = gate_check(track, thresholds)
        out.append({
            "id": str(c.id), "instrument": c.instrument, "timeframe": c.timeframe,
            "enabled": c.enabled, "max_auto_per_day": c.max_auto_per_day,
            "risk_pct": float(c.risk_pct),
            "window_start_h": c.window_start_h, "window_end_h": c.window_end_h,
            "track_record": track,
            "eligible": denial is None, "gate_denial": denial,
        })
    return {"items": out, "thresholds": thresholds,
            "execution_enabled": bool(cfg and cfg.enabled),
            "halted": bool(cfg and cfg.halted)}


@router.put("/automation/cohorts")
async def upsert_cohort(body: CohortIn, auth: Auth, session: TenantSession):
    """Admin-only. Enabling is refused server-side while the cohort's paper
    track record is below the gate — not just hidden in the UI (DoD)."""
    from harmony_core.execution import cohort_track_record, gate_check
    from harmony_core.models import AutomationCohort

    if auth.role not in ("admin", "super_admin"):
        raise HTTPException(403, "only an admin can configure automation")
    cfg = await _load_config(session, auth)
    if body.enabled and (cfg is None or not cfg.enabled):
        raise HTTPException(409, "demo execution must be enabled first")

    instrument = body.instrument.upper().strip()
    if body.enabled:
        track = await cohort_track_record(session, instrument, body.timeframe)
        thresholds = ((cfg.mandate or {}) if cfg else {}).get("automation")
        denial = gate_check(track, thresholds)
        if denial:
            raise HTTPException(422, f"track-record gate: {denial}")

    cohort = (
        await session.execute(
            select(AutomationCohort).where(
                AutomationCohort.instrument == instrument,
                AutomationCohort.timeframe == body.timeframe,
            )
        )
    ).scalar_one_or_none()
    if cohort is None:
        cohort = AutomationCohort(
            tenant_id=auth.tenant_id, instrument=instrument,
            timeframe=body.timeframe, created_by=auth.user_id,
        )
        session.add(cohort)
    cohort.enabled = body.enabled
    cohort.max_auto_per_day = body.max_auto_per_day
    cohort.risk_pct = body.risk_pct
    cohort.window_start_h = body.window_start_h
    cohort.window_end_h = body.window_end_h
    await session.flush()
    return {"id": str(cohort.id), "enabled": cohort.enabled}


@router.post("/automation/cohorts/{cohort_id}/halt", status_code=202)
async def halt_cohort(cohort_id: uuid.UUID, auth: Auth, session: TenantSession):
    """One-tap 'halt this cohort' from the auto-order notification —
    any member, instantly."""
    from harmony_core.models import AutomationCohort

    cohort = await session.get(AutomationCohort, cohort_id)
    if cohort is None:
        raise HTTPException(404, "cohort not found")
    cohort.enabled = False
    return {"enabled": False}


@router.get("/automation/audit")
async def automation_audit(auth: Auth, session: TenantSession, limit: int = 100):
    """Joined audit trail: every paper order back to the signal and analysis
    that produced it, auto vs manual tagged."""
    rows = (
        await session.execute(
            select(PaperOrder, Signal, PaperPosition)
            .join(Signal, Signal.id == PaperOrder.signal_id, isouter=True)
            .join(PaperPosition, PaperPosition.order_id == PaperOrder.id,
                  isouter=True)
            .order_by(PaperOrder.created_at.desc())
            .limit(min(limit, 500))
        )
    ).all()
    return {"items": [
        {
            "order_id": str(o.id),
            "auto": o.idempotency_key.startswith("auto-"),
            "instrument": o.instrument, "direction": o.direction,
            "units": float(o.units), "status": o.status,
            "fill_price": float(o.fill_price) if o.fill_price else None,
            "broker_txn_id": o.broker_txn_id,
            "signal_id": str(o.signal_id) if o.signal_id else None,
            "analysis_id": str(s.analysis_id) if s else None,
            "timeframe": s.timeframe if s else None,
            "rating": s.rating if s else None,
            "position_status": p.status if p else None,
            "realized_pnl": float(p.realized_pnl) if p and p.realized_pnl is not None else None,
            "created_at": o.created_at.isoformat(),
        }
        for o, s, p in rows
    ]}


@router.post("/execution/halt", status_code=202)
async def halt_trading(auth: Auth, session: TenantSession):
    """Kill switch — any member can pull it (safety beats hierarchy)."""
    cfg = await _load_config(session, auth)
    if cfg is None:
        raise HTTPException(409, "demo execution is not configured")
    cfg.halted = True
    cfg.halted_at = utcnow()
    return {"halted": True}


@router.post("/execution/resume", status_code=202)
async def resume_trading(auth: Auth, session: TenantSession):
    if auth.role not in ("admin", "super_admin"):
        raise HTTPException(403, "only an admin can release the kill switch")
    cfg = await _load_config(session, auth)
    if cfg is None:
        raise HTTPException(409, "demo execution is not configured")
    cfg.halted = False
    cfg.halted_at = None
    return {"halted": False}
