"""PS-D — one shared filter grammar (TradingView-grade), reused everywhere.

A single URL convention + one set of operators drives signals, analyses,
reports, demo trades, and performance. State lives entirely in query params so
every filtered view is shareable and back-button-safe; queries are compiled to
indexed server-side SQL, never client-side filtering of unbounded lists.

URL convention (all values are plain, URL-encoded query params):
    multi (comma):   ?symbol=EURUSD,GBPUSD
    enum multi:      ?status=active,triggered
    numeric range:   ?conviction_gte=0.7&conviction_lte=0.95
    date window:     ?created=this_month   (keyword) or
                     ?created_from=2026-07-01&created_to=2026-07-31 (ISO)
    session:         ?session=london       (london|ny|asia|sydney)
    exists flag:     ?executed=false&has_note=true

Keywords for date windows: today, 24h, 7d, this_week, this_month, london_today.
Numeric ranges use the `_gte` / `_lte` suffixes (inclusive). Every field maps to
a real column (see models.py); nothing here invents data.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from typing import Any, Iterable

from sqlalchemy import and_, exists, extract, func, or_, select

from .models import OperatorNote, PaperOrder, Signal, SignalValidation

# canonical timeframes are ("15m","1h","4h","1d"); accept common human spellings
_TF_ALIASES = {
    "m15": "15m", "15m": "15m", "15": "15m",
    "h1": "1h", "1h": "1h", "60m": "1h",
    "h4": "4h", "4h": "4h", "240m": "4h",
    "d1": "1d", "1d": "1d", "d": "1d", "daily": "1d",
}


def _normalize_tf(v: str) -> str:
    return _TF_ALIASES.get(v.strip().lower(), v.strip().lower())

# ── operator helpers (the shared grammar) ─────────────────────────────────

TRUE = {"1", "true", "yes", "on"}
FALSE = {"0", "false", "no", "off"}

# session → (start_hour, end_hour) in UTC. Wrapping windows (start > end) span
# midnight. Approximate liquid-hours, not exchange-precise.
SESSIONS: dict[str, tuple[int, int]] = {
    "sydney": (21, 6),
    "asia": (23, 8),   # Tokyo
    "tokyo": (23, 8),
    "london": (7, 16),
    "ny": (12, 21),
    "newyork": (12, 21),
}


def _get(params: dict[str, Any], key: str) -> str | None:
    v = params.get(key)
    if v is None:
        return None
    v = str(v).strip()
    return v or None


def csv(params: dict[str, Any], key: str, *, upper: bool = False) -> list[str] | None:
    raw = _get(params, key)
    if raw is None:
        return None
    out = [p.strip() for p in raw.split(",") if p.strip()]
    if upper:
        out = [p.upper() for p in out]
    return out or None


def num(params: dict[str, Any], key: str) -> float | None:
    raw = _get(params, key)
    if raw is None:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def flag(params: dict[str, Any], key: str) -> bool | None:
    raw = _get(params, key)
    if raw is None:
        return None
    low = raw.lower()
    if low in TRUE:
        return True
    if low in FALSE:
        return False
    return None


def date_window(
    params: dict[str, Any], base: str, now: datetime
) -> tuple[datetime | None, datetime | None]:
    """Return (start, end) for a `base` date field. Keyword via `?{base}=…`,
    or explicit ISO via `?{base}_from=…&{base}_to=…` (explicit wins)."""
    frm = _get(params, f"{base}_from")
    to = _get(params, f"{base}_to")
    if frm or to:
        return (_parse_iso(frm), _parse_iso(to))
    kw = _get(params, base)
    if not kw:
        return (None, None)
    kw = kw.lower()
    if kw == "today":
        start = datetime.combine(now.date(), time.min, tzinfo=timezone.utc)
        return (start, now)
    if kw == "24h":
        return (now - timedelta(hours=24), now)
    if kw == "7d":
        return (now - timedelta(days=7), now)
    if kw == "this_week":
        start = datetime.combine(
            (now - timedelta(days=now.weekday())).date(), time.min, tzinfo=timezone.utc
        )
        return (start, now)
    if kw == "this_month":
        start = datetime.combine(now.date().replace(day=1), time.min, tzinfo=timezone.utc)
        return (start, now)
    if kw == "london_today":
        # London liquid hours *today* (07:00–16:00 UTC)
        d = now.date()
        return (
            datetime.combine(d, time(7), tzinfo=timezone.utc),
            datetime.combine(d, time(16), tzinfo=timezone.utc),
        )
    return (None, None)


def _parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def session_condition(column, name: str):
    """A WHERE condition restricting `column`'s UTC hour to a session window."""
    bounds = SESSIONS.get(name.lower())
    if bounds is None:
        return None
    lo, hi = bounds
    hour = extract("hour", column)
    if lo <= hi:
        return and_(hour >= lo, hour < hi)
    return or_(hour >= lo, hour < hi)  # wraps midnight


# ── entity: signals (the richest surface) ─────────────────────────────────


class Build:
    """Accumulated compile result: WHERE conditions + which joins are needed."""

    def __init__(self) -> None:
        self.conditions: list[Any] = []
        self.join_validation = False

    def add(self, cond) -> None:
        if cond is not None:
            self.conditions.append(cond)


def _tf_list(vals: list[str] | None) -> list[str] | None:
    if not vals:
        return None
    return [_normalize_tf(v) for v in vals]


def build_signal_filters(params: dict[str, Any], now: datetime | None = None) -> Build:
    """Compile the full signal criteria set. Pure — unit-testable without a DB.

    Joined columns (conviction/win-rate/expectancy/max-DD) set
    `join_validation`; the caller must inner-join SignalValidation when set.
    Existence criteria (executed / has_note) are correlated subqueries and need
    no join.
    """
    now = now or datetime.now(timezone.utc)
    b = Build()

    if (v := csv(params, "symbol", upper=True)):
        b.add(Signal.ticker.in_(v))
    if (v := csv(params, "asset_class")):
        b.add(Signal.asset_class.in_([x.lower() for x in v]))
    if (v := _tf_list(csv(params, "timeframe"))):
        b.add(Signal.timeframe.in_(v))
    if (v := csv(params, "direction")):
        b.add(Signal.direction.in_([x.lower() for x in v]))
    # `lifecycle` (not `status`) — `status` is the coarse view selector on the
    # legacy /ideas endpoint; keeping them distinct avoids a param collision.
    if (v := csv(params, "lifecycle")):
        b.add(Signal.status.in_([x.lower() for x in v]))
    if (v := csv(params, "operator_status")):
        b.add(Signal.operator_status.in_([x.lower() for x in v]))
    if (v := csv(params, "outcome")):
        b.add(Signal.outcome.in_([x.lower() for x in v]))

    # numeric ranges on the signal itself
    if (n := num(params, "rating_gte")) is not None:
        b.add(Signal.rating >= n)
    if (n := num(params, "rating_lte")) is not None:
        b.add(Signal.rating <= n)
    if (n := num(params, "confidence_gte")) is not None:
        b.add(Signal.confidence >= n)
    if (n := num(params, "confidence_lte")) is not None:
        b.add(Signal.confidence <= n)
    # R proxy: realized move %, kept explicit so the label stays honest
    if (n := num(params, "move_pct_gte")) is not None:
        b.add(Signal.realized_move_pct >= n)
    if (n := num(params, "move_pct_lte")) is not None:
        b.add(Signal.realized_move_pct <= n)

    # date windows (created is the default lifecycle stamp; as_of is the bar)
    start, end = date_window(params, "created", now)
    if start is not None:
        b.add(Signal.created_at >= start)
    if end is not None:
        b.add(Signal.created_at <= end)
    a_start, a_end = date_window(params, "as_of", now)
    if a_start is not None:
        b.add(Signal.as_of_at >= a_start)
    if a_end is not None:
        b.add(Signal.as_of_at <= a_end)

    # session applies to the bar time (as_of), falling back to created
    if (sess := _get(params, "session")):
        col = func.coalesce(Signal.as_of_at, Signal.created_at)
        b.add(session_condition(col, sess))

    # joined validation thresholds
    if (n := num(params, "conviction_gte")) is not None:
        b.add(SignalValidation.conviction_score >= n); b.join_validation = True
    if (n := num(params, "conviction_lte")) is not None:
        b.add(SignalValidation.conviction_score <= n); b.join_validation = True
    if (n := num(params, "win_rate_gte")) is not None:
        b.add(SignalValidation.win_rate >= n); b.join_validation = True
    if (n := num(params, "win_rate_lte")) is not None:
        b.add(SignalValidation.win_rate <= n); b.join_validation = True
    if (n := num(params, "expectancy_gte")) is not None:
        b.add(SignalValidation.expectancy >= n); b.join_validation = True
    if (n := num(params, "max_dd_lte")) is not None:
        b.add(SignalValidation.max_drawdown_pct <= n); b.join_validation = True

    # existence flags (no join — correlated subqueries)
    ex = flag(params, "executed")
    if ex is not None:
        placed = exists().where(PaperOrder.signal_id == Signal.id)
        b.add(placed if ex else ~placed)
    note = flag(params, "has_note")
    if note is not None:
        has = exists().where(OperatorNote.signal_id == Signal.id)
        b.add(has if note else ~has)

    return b


def signal_query(params: dict[str, Any], now: datetime | None = None):
    """Convenience: a ready `select(Signal)` with all filters applied."""
    b = build_signal_filters(params, now)
    q = select(Signal)
    if b.join_validation:
        q = q.join(SignalValidation, SignalValidation.signal_id == Signal.id)
    if b.conditions:
        q = q.where(and_(*b.conditions))
    return q


# ── generic column filters (analyses / reports / demo-trades / performance) ──
#
# The same operators drive the other surfaces; each entity exposes only the
# columns it actually has. These return condition lists for the caller to apply.


def build_generic_filters(
    params: dict[str, Any],
    *,
    ticker_col,
    asset_col=None,
    timeframe_col=None,
    direction_col=None,
    status_col=None,
    date_col=None,
    now: datetime | None = None,
) -> list[Any]:
    now = now or datetime.now(timezone.utc)
    conds: list[Any] = []
    if (v := csv(params, "symbol", upper=True)) and ticker_col is not None:
        conds.append(ticker_col.in_(v))
    if (v := csv(params, "asset_class")) and asset_col is not None:
        conds.append(asset_col.in_([x.lower() for x in v]))
    if (v := _tf_list(csv(params, "timeframe"))) and timeframe_col is not None:
        conds.append(timeframe_col.in_(v))
    if (v := csv(params, "direction")) and direction_col is not None:
        conds.append(direction_col.in_([x.lower() for x in v]))
    if (v := csv(params, "status")) and status_col is not None:
        conds.append(status_col.in_([x.lower() for x in v]))
    if date_col is not None:
        start, end = date_window(params, "created", now)
        if start is not None:
            conds.append(date_col >= start)
        if end is not None:
            conds.append(date_col <= end)
        if (sess := _get(params, "session")):
            c = session_condition(date_col, sess)
            if c is not None:
                conds.append(c)
    return conds


# The catalog of criteria, surfaced to the web filter-bar so both sides agree
# on names (single source of truth). type drives the UI control.
CRITERIA: list[dict[str, Any]] = [
    {"field": "symbol", "type": "symbol_multi", "label": "Symbol"},
    {"field": "asset_class", "type": "enum_multi", "label": "Asset class",
     "options": ["equity", "index", "fx", "metal", "crypto"]},
    {"field": "timeframe", "type": "enum_multi", "label": "Timeframe",
     "options": ["15m", "1h", "4h", "1d"]},
    {"field": "direction", "type": "enum_multi", "label": "Direction",
     "options": ["buy", "sell", "watch"]},
    {"field": "lifecycle", "type": "enum_multi", "label": "Lifecycle",
     "options": ["active", "triggered", "stopped", "expired"]},
    {"field": "operator_status", "type": "enum_multi", "label": "Operator",
     "options": ["approve", "reject", "needs_review", "escalate", "archive"]},
    {"field": "outcome", "type": "enum_multi", "label": "Outcome",
     "options": ["win", "loss", "neutral"]},
    {"field": "rating", "type": "int_range", "label": "Rating", "min": 1, "max": 5},
    {"field": "confidence", "type": "float_range", "label": "Confidence", "min": 0, "max": 1},
    {"field": "conviction", "type": "float_range", "label": "Conviction (VT)", "min": 0, "max": 1},
    {"field": "win_rate", "type": "float_range", "label": "Validated win-rate", "min": 0, "max": 1},
    {"field": "expectancy", "type": "float_min", "label": "Expectancy ≥"},
    {"field": "max_dd", "type": "float_max", "label": "Max drawdown ≤"},
    {"field": "move_pct", "type": "float_range", "label": "Realized move %"},
    {"field": "created", "type": "date_window", "label": "Date",
     "options": ["today", "24h", "7d", "this_week", "this_month", "london_today"]},
    {"field": "session", "type": "enum", "label": "Session",
     "options": ["london", "ny", "asia", "sydney"]},
    {"field": "executed", "type": "bool", "label": "Executed"},
    {"field": "has_note", "type": "bool", "label": "Operator note"},
]


def active_filter_keys(params: dict[str, Any]) -> list[str]:
    """Which known filter params are actually set (for chips / share-count)."""
    keys: list[str] = []
    known = {c["field"] for c in CRITERIA}
    suffixes = ("", "_gte", "_lte", "_from", "_to")
    for c in known:
        for suf in suffixes:
            if _get(params, f"{c}{suf}") is not None:
                keys.append(f"{c}{suf}")
    return keys
