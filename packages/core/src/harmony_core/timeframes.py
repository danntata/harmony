"""Timeframe semantics (FX-B): candle boundaries, session calendar, bar math.

Analyses anchor to the **last closed candle** — never a forming bar. H4 is
the flagship (6 candles per trading day); M15 is the floor (a full agent run
takes minutes, so sub-M15 is out of scope by physics).

Candle alignment is broker-time-configurable via CANDLE_ALIGNMENT_OFFSET_H
(default 0 = UTC-aligned 00/04/08/12/16/20). FX session: 24/5, weekly close
Friday 22:00 UTC, weekly open Sunday 22:00 UTC.
"""

import os
from datetime import datetime, timedelta, timezone

TIMEFRAMES = ("15m", "1h", "4h", "1d")
INTRADAY = ("15m", "1h", "4h")

MINUTES = {"15m": 15, "1h": 60, "4h": 240, "1d": 1440}

# Reflection/expiry horizon: grade a decision over the next N bars of its own
# timeframe (H4 → 6 bars ≈ one trading day).
HORIZON_BARS = {"15m": 8, "1h": 6, "4h": 6, "1d": 21}

# Per-timeframe context scaling (FX-B): news lookback + debate rounds default
NEWS_LOOKBACK_HOURS = {"15m": 6, "1h": 12, "4h": 48, "1d": 168}
DEFAULT_DEBATE_ROUNDS = {"15m": 1, "1h": 1, "4h": 1, "1d": 2}

FX_WEEK_CLOSE = (4, 22)  # Friday 22:00 UTC
FX_WEEK_OPEN = (6, 22)  # Sunday 22:00 UTC

SESSIONS_UTC = (  # (name, open_hour, close_hour) — DST-naive, documented in UI
    ("Sydney", 21, 6),
    ("Tokyo", 0, 9),
    ("London", 7, 16),
    ("New York", 12, 21),
)


def _alignment() -> timedelta:
    return timedelta(hours=int(os.environ.get("CANDLE_ALIGNMENT_OFFSET_H", "0")))


def duration(timeframe: str) -> timedelta:
    return timedelta(minutes=MINUTES[timeframe])


def last_closed_boundary(now: datetime, timeframe: str) -> datetime:
    """Close time of the last fully closed candle at or before `now`."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    offset = _alignment()
    shifted = now - offset
    if timeframe == "1d":
        boundary = shifted.replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        minutes = MINUTES[timeframe]
        total = shifted.hour * 60 + shifted.minute
        floored = (total // minutes) * minutes
        boundary = shifted.replace(
            hour=floored // 60, minute=floored % 60, second=0, microsecond=0
        )
    return boundary + offset


def fx_session_open(at: datetime) -> bool:
    """24/5: closed from Friday 22:00 UTC to Sunday 22:00 UTC."""
    at = at.astimezone(timezone.utc)
    wd, hr = at.weekday(), at.hour
    if wd == 5:  # Saturday
        return False
    if wd == 4 and hr >= FX_WEEK_CLOSE[1]:  # Friday after close
        return False
    if wd == 6 and hr < FX_WEEK_OPEN[1]:  # Sunday before open
        return False
    return True


def session_status(now: datetime) -> list[dict]:
    """Session clock strip data (UI)."""
    now = now.astimezone(timezone.utc)
    out = []
    for name, open_h, close_h in SESSIONS_UTC:
        if open_h < close_h:
            active = open_h <= now.hour < close_h
        else:  # crosses midnight
            active = now.hour >= open_h or now.hour < close_h
        out.append({"name": name, "open_utc": open_h, "close_utc": close_h,
                    "active": active and fx_session_open(now)})
    return out


def bars_expiry(as_of: datetime, timeframe: str, asset_class: str) -> datetime:
    """Expiry = N bars of the signal's own timeframe past its anchor.

    For FX/metal intraday, bars that fall in the weekend gap don't count —
    approximated by adding 48h whenever the naive window crosses Friday close.
    """
    span = duration(timeframe) * HORIZON_BARS[timeframe]
    expiry = as_of + span
    if asset_class in ("fx", "metal") and timeframe in INTRADAY:
        probe = as_of
        while probe < expiry:
            probe += timedelta(hours=1)
            if not fx_session_open(probe):
                expiry += timedelta(hours=48)
                break
    return expiry


def due_boundary(now: datetime, timeframe: str, asset_class: str,
                 tolerance_minutes: int = 16) -> datetime | None:
    """The candle-close scheduler's core: returns the boundary that just
    closed (within tolerance) if one is due and the session is open."""
    boundary = last_closed_boundary(now, timeframe)
    age = (now.astimezone(timezone.utc) - boundary).total_seconds() / 60
    if age > tolerance_minutes:
        return None
    if asset_class in ("fx", "metal") and not fx_session_open(boundary):
        return None
    if asset_class in ("equity", "index", "option") and boundary.weekday() >= 5:
        return None
    return boundary
