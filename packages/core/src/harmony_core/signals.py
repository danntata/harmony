"""Signal derivation + lifecycle evaluation (docs/07 module 4).

Derivation: conviction decisions become trade ideas — rating ≥4 → buy,
≤2 → sell, 3 with confidence ≥0.75 → watch. Levels come from the Trader's
structured proposal when coherent, else from percentage fallbacks off the
current price (also covers real-engine runs until typed parsing lands).

Evaluation (cron + on-demand): entry-zone / stop-proximity one-shot alerts,
then close on target (triggered), stop (stopped), or expiry — recording the
realized move for Phase 10 accuracy stats.
"""

import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .marketdata import get_candles
from .models import Report, Signal

STOP_PROXIMITY_PCT = 2.0
DEFAULT_EXPIRY_DAYS = 30

# Fallback level percentages (long side; mirrored for sells)
FALLBACK = {"entry_low": 0.97, "entry_high": 1.0, "stop": 0.94, "target": 1.11}


def _horizon_to_expiry(horizon: str | None, now: datetime) -> datetime:
    if horizon:
        matches = re.findall(r"(\d+)\s*(day|week|month)", horizon.lower())
        if matches:
            n, unit = matches[-1]  # upper bound of "2-6 weeks"
            days = int(n) * {"day": 1, "week": 7, "month": 30}[unit]
            return now + timedelta(days=days)
    return now + timedelta(days=DEFAULT_EXPIRY_DAYS)


async def latest_price(redis, ticker: str) -> float | None:
    payload = await get_candles(redis, ticker)
    candles = payload.get("candles") or []
    return float(candles[-1]["close"]) if candles else None


def _coherent_long(levels: dict) -> bool:
    try:
        return (
            levels["stop_loss"] < levels["entry_low"] <= levels["entry_high"] < levels["take_profit"]
        )
    except (KeyError, TypeError):
        return False


def derive_levels(
    direction: str, proposal: dict, price: float, symbol: str = ""
) -> dict:
    """Trader proposal levels when coherent for the direction; else fallback.
    Fallback arithmetic rounds at the instrument's precision (5dp FX — FX-A)."""
    from .instruments import decimals_for

    dp = decimals_for(symbol) if symbol else 4
    zone = proposal.get("entry_zone") or [None, None]
    levels = {
        "entry_low": zone[0],
        "entry_high": zone[1],
        "stop_loss": proposal.get("stop_loss"),
        "take_profit": proposal.get("take_profit"),
    }
    if direction == "buy" and _coherent_long(levels):
        return levels
    if direction == "sell":
        # Mirror the long-side fallback below the market.
        return {
            "entry_low": round(price * (2 - FALLBACK["entry_high"]), dp),
            "entry_high": round(price * (2 - FALLBACK["entry_low"]), dp),
            "stop_loss": round(price * (2 - FALLBACK["stop"]), dp),
            "take_profit": round(price * (2 - FALLBACK["target"]), dp),
        }
    return {
        "entry_low": round(price * FALLBACK["entry_low"], dp),
        "entry_high": round(price * FALLBACK["entry_high"], dp),
        "stop_loss": round(price * FALLBACK["stop"], dp),
        "take_profit": round(price * FALLBACK["target"], dp),
    }


async def create_signal_from_report(
    session: AsyncSession, redis, report: Report,
    timeframe: str = "1d", as_of_at: datetime | None = None,
) -> Signal | None:
    decision = report.decision or {}
    rating = decision.get("rating")
    confidence = decision.get("confidence")
    if not isinstance(rating, int):
        return None
    if rating >= 4:
        direction = "buy"
    elif rating <= 2:
        direction = "sell"
    elif confidence is not None and float(confidence) >= 0.75:
        direction = "watch"
    else:
        return None

    price = await latest_price(redis, report.ticker)
    if price is None:
        return None
    proposal = (report.sections or {}).get("proposal") or {}
    levels = (
        derive_levels(direction, proposal, price, report.ticker)
        if direction != "watch"
        else {"entry_low": None, "entry_high": None, "stop_loss": None, "take_profit": None}
    )
    now = datetime.now(timezone.utc)
    # FX-B timeframe-aware horizon: intraday signals expire after N bars of
    # their own timeframe (weekend-gap aware); daily keeps the horizon parse.
    if timeframe != "1d":
        from .timeframes import bars_expiry

        expires_at = bars_expiry(as_of_at or now, timeframe, report.asset_class)
    else:
        expires_at = _horizon_to_expiry(decision.get("horizon"), now)
    signal = Signal(
        tenant_id=report.tenant_id,
        analysis_id=report.analysis_id,
        ticker=report.ticker,
        asset_class=report.asset_class,
        timeframe=timeframe,
        as_of_at=as_of_at,
        direction=direction,
        rating=rating,
        confidence=confidence,
        position_size_pct=proposal.get("magnitude_pct"),
        reasoning=decision.get("thesis_summary") or decision.get("raw", "")[:2000],
        risk_factors=decision.get("key_risks") or [],
        horizon=decision.get("horizon"),
        price_at_signal=price,
        expires_at=expires_at,
        **levels,
    )
    session.add(signal)
    return signal


async def _set_alpha(redis, signal: Signal) -> None:
    """Alpha vs the instrument-class benchmark over the signal's lifetime
    (FX/metals grade raw; crypto vs BTC; equities vs SPY — FX-A)."""
    from .market import alpha_for, benchmark_for, benchmark_move_between

    if signal.realized_move_pct is None or signal.closed_at is None:
        return
    benchmark = benchmark_for(signal.asset_class or "equity")
    move = await benchmark_move_between(
        redis, benchmark, signal.created_at, signal.closed_at
    )
    signal.alpha_vs_spy = _clamp_pct(alpha_for(
        signal.direction, float(signal.realized_move_pct), move
    ))


def _clamp_pct(value: float | None) -> float | None:
    """Clamp to the Numeric(8,4) column range. A signal whose levels are on a
    wildly different scale than its price feed (bad data, synthetic rows)
    must degrade to a saturated value — never overflow and kill the whole
    evaluate pass for the tenant."""
    if value is None:
        return None
    return round(max(-9999.9999, min(9999.9999, value)), 4)


def _close(signal: Signal, status: str, price: float, now: datetime) -> None:
    signal.status = status
    signal.closed_at = now
    signal.close_price = price
    base = float(signal.price_at_signal or price)
    move = (price - base) / base * 100 if base else 0.0
    if signal.direction == "sell":
        move = -move  # a short wins when price falls
    signal.realized_move_pct = _clamp_pct(move)
    signal.outcome = "win" if move > 1 else "loss" if move < -1 else "neutral"


async def evaluate_signals(session: AsyncSession, redis) -> list[dict]:
    """Advance every active signal in the current tenant session.

    Returns alert events for the caller to fan out as notifications:
    [{kind: entry_zone|stop_proximity|closed, signal, price}, ...]
    """
    now = datetime.now(timezone.utc)
    events: list[dict] = []
    active = (
        (await session.execute(select(Signal).where(Signal.status == "active")))
        .scalars().all()
    )
    for signal in active:
        price = await latest_price(redis, signal.ticker)
        if price is None:
            continue

        if signal.expires_at and now >= signal.expires_at:
            _close(signal, "expired", price, now)
            await _set_alpha(redis, signal)
            events.append({"kind": "closed", "signal": signal, "price": price})
            continue
        if signal.direction == "watch":
            continue

        stop = float(signal.stop_loss) if signal.stop_loss is not None else None
        target = float(signal.take_profit) if signal.take_profit is not None else None
        lo = float(signal.entry_low) if signal.entry_low is not None else None
        hi = float(signal.entry_high) if signal.entry_high is not None else None
        long_side = signal.direction == "buy"

        hit_target = target is not None and (price >= target if long_side else price <= target)
        hit_stop = stop is not None and (price <= stop if long_side else price >= stop)
        if hit_target or hit_stop:
            _close(signal, "triggered" if hit_target else "stopped", price, now)
            await _set_alpha(redis, signal)
            events.append({"kind": "closed", "signal": signal, "price": price})
            continue

        if (
            not signal.notified_entry
            and lo is not None and hi is not None and lo <= price <= hi
        ):
            signal.notified_entry = True
            events.append({"kind": "entry_zone", "signal": signal, "price": price})
        if not signal.notified_stop and stop is not None:
            proximity = abs(price - stop) / price * 100
            if proximity <= STOP_PROXIMITY_PCT:
                signal.notified_stop = True
                events.append({"kind": "stop_proximity", "signal": signal, "price": price})
    return events
