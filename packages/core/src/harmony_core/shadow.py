"""Shadow Account core (VT-D): journal parsing, behavior diagnostics,
Harmony adherence comparison.

Journals are PII: rows live in RLS'd tables, encrypted at rest by Postgres
volume policy, and die with the account (GDPR delete cascades).

The four bias diagnostics are Harmony-computed deterministic heuristics over
the user's own fills (documented below, unit-tested on fixtures). VT's
agentic journal deep-dive (implicit-rule extraction + shadow backtest) rides
the same session flow as validation and is credits-gated — its absence never
blocks the diagnostics or the adherence comparison.

Wellbeing rule (task DoD): every diagnostic surfaces as "detected /
not detected + evidence", framed as improvable behavior. Nothing here scores
or rewards trade frequency, size, or leverage.
"""

import csv
import io
from datetime import datetime, timezone

# Column aliases seen across broker exports (OANDA, MT4/5, IBKR, generic)
COLUMN_ALIASES = {
    "instrument": ("instrument", "symbol", "ticker", "pair", "market"),
    "direction": ("direction", "side", "type", "action", "buy/sell"),
    "units": ("units", "size", "quantity", "qty", "volume", "lots", "amount"),
    "entry_price": ("entry_price", "entry", "open_price", "open", "price_open",
                    "avg_entry_price", "fill_price"),
    "exit_price": ("exit_price", "exit", "close_price", "close", "price_close",
                   "avg_exit_price"),
    "entry_time": ("entry_time", "open_time", "opened", "open_date",
                   "entry_date", "time_open", "date"),
    "exit_time": ("exit_time", "close_time", "closed", "close_date",
                  "exit_date", "time_close"),
    "pnl": ("pnl", "profit", "profit_loss", "p&l", "p/l", "net_pnl",
            "realized_pnl", "net"),
}

REQUIRED = ("instrument", "direction", "entry_price", "entry_time")


def detect_columns(header: list[str]) -> dict:
    """Map our canonical fields → the journal's column names (best effort)."""
    normalized = {h.strip().lower().replace(" ", "_"): h for h in header}
    mapping = {}
    for field, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in normalized:
                mapping[field] = normalized[alias]
                break
    return mapping


def _parse_time(value: str) -> datetime | None:
    value = (value or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M",
                "%Y-%m-%d", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y",
                "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%m/%d/%Y",
                "%Y.%m.%d %H:%M:%S", "%Y.%m.%d %H:%M"):
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:  # ISO with offset
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _num(value) -> float | None:
    try:
        return float(str(value).replace(",", "").replace("$", "").strip())
    except (TypeError, ValueError):
        return None


def parse_journal(text: str, mapping: dict | None = None) -> tuple[list[dict], list[str]]:
    """CSV text → normalized closed-trade dicts + row-level warnings.
    Never raises on bad rows; they become warnings (the user sees them in
    the mapping preview)."""
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        return [], ["file has no header row"]
    mapping = mapping or detect_columns(list(reader.fieldnames))
    missing = [f for f in REQUIRED if f not in mapping]
    if missing:
        return [], [f"cannot detect required column(s): {', '.join(missing)}"]

    trades, warnings = [], []
    for i, row in enumerate(reader, start=2):
        def col(field):
            name = mapping.get(field)
            return row.get(name) if name else None

        direction_raw = str(col("direction") or "").strip().lower()
        direction = ("buy" if direction_raw in ("buy", "long", "b", "bot")
                     else "sell" if direction_raw in ("sell", "short", "s", "sld")
                     else None)
        entry_time = _parse_time(col("entry_time"))
        entry_price = _num(col("entry_price"))
        instrument = str(col("instrument") or "").strip().upper()
        if not instrument or direction is None or entry_price is None or entry_time is None:
            warnings.append(f"row {i}: unparseable (skipped)")
            continue
        exit_price = _num(col("exit_price"))
        pnl = _num(col("pnl"))
        units = abs(_num(col("units")) or 0) or None
        if pnl is None and exit_price is not None and units:
            signed = units if direction == "buy" else -units
            pnl = round((exit_price - entry_price) * signed, 2)
        trades.append({
            "instrument": instrument,
            "direction": direction,
            "units": units,
            "entry_price": entry_price,
            "exit_price": exit_price,
            "entry_time": entry_time,
            "exit_time": _parse_time(col("exit_time")),
            "pnl": pnl,
        })
    return trades, warnings


# ── trading profile + the four bias diagnostics ──────────────────────────


def _holding_days(t: dict) -> float | None:
    if t["exit_time"] and t["entry_time"]:
        return max(0.0, (t["exit_time"] - t["entry_time"]).total_seconds() / 86400)
    return None


def build_profile(trades: list[dict]) -> dict:
    """Aggregate stats + all four bias diagnostics. Deterministic; every
    diagnostic carries its evidence so the UI never asserts without showing
    the numbers."""
    closed = [t for t in trades if t["pnl"] is not None]
    wins = [t for t in closed if t["pnl"] > 0]
    losses = [t for t in closed if t["pnl"] < 0]
    holds = [d for d in (_holding_days(t) for t in closed) if d is not None]

    equity, peak, max_dd = 0.0, 0.0, 0.0
    for t in sorted(closed, key=lambda t: t["exit_time"] or t["entry_time"]):
        equity += t["pnl"]
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)

    avg_win = sum(t["pnl"] for t in wins) / len(wins) if wins else None
    avg_loss = abs(sum(t["pnl"] for t in losses) / len(losses)) if losses else None
    return {
        "trades": len(trades),
        "closed": len(closed),
        "win_rate": round(len(wins) / len(closed), 4) if closed else None,
        "avg_holding_days": round(sum(holds) / len(holds), 2) if holds else None,
        "pnl_total": round(sum(t["pnl"] for t in closed), 2) if closed else None,
        "pnl_ratio": (round(avg_win / avg_loss, 2)
                      if avg_win is not None and avg_loss else None),
        "max_drawdown": round(max_dd, 2) if closed else None,
        "diagnostics": {
            "disposition_effect": _diag_disposition(wins, losses),
            "overtrading": _diag_overtrading(closed),
            "momentum_chasing": _diag_momentum_chasing(closed),
            "anchoring": _diag_anchoring(closed),
        },
    }


def _diag_disposition(wins: list[dict], losses: list[dict]) -> dict:
    """Selling winners fast, riding losers long (Shefrin-Statman)."""
    win_holds = [d for d in (_holding_days(t) for t in wins) if d is not None]
    loss_holds = [d for d in (_holding_days(t) for t in losses) if d is not None]
    if len(win_holds) < 3 or len(loss_holds) < 3:
        return {"detected": None, "note": "not enough closed trades with timestamps"}
    avg_w = sum(win_holds) / len(win_holds)
    avg_l = sum(loss_holds) / len(loss_holds)
    ratio = avg_l / avg_w if avg_w > 0 else None
    return {
        "detected": bool(ratio and ratio > 1.5),
        "avg_winner_holding_days": round(avg_w, 2),
        "avg_loser_holding_days": round(avg_l, 2),
        "ratio": round(ratio, 2) if ratio else None,
        "note": "losers held substantially longer than winners"
        if ratio and ratio > 1.5 else "holding times look symmetric",
    }


def _diag_overtrading(closed: list[dict]) -> dict:
    """Bursts of many trades in a day, especially after losses."""
    if len(closed) < 10:
        return {"detected": None, "note": "not enough closed trades"}
    by_day: dict[str, int] = {}
    for t in closed:
        day = (t["entry_time"]).date().isoformat()
        by_day[day] = by_day.get(day, 0) + 1
    days = len(by_day)
    per_day = len(closed) / days
    burst_days = sum(1 for n in by_day.values() if n >= max(4, per_day * 3))
    # revenge pattern: trade opened within 2h of a losing close
    revenge = 0
    ordered = sorted(closed, key=lambda t: t["entry_time"])
    for prev, nxt in zip(ordered, ordered[1:]):
        if (prev["pnl"] is not None and prev["pnl"] < 0 and prev["exit_time"]
                and (nxt["entry_time"] - prev["exit_time"]).total_seconds() < 7200):
            revenge += 1
    return {
        "detected": bool(burst_days >= 2 or revenge >= max(3, len(closed) // 10)),
        "avg_trades_per_active_day": round(per_day, 2),
        "burst_days": burst_days,
        "reentries_within_2h_of_a_loss": revenge,
        "note": "clusters of rapid re-entry after losses"
        if revenge >= 3 else "trade pacing looks steady",
    }


def _diag_momentum_chasing(closed: list[dict]) -> dict:
    """Entries that immediately go against the trade suggest buying tops /
    selling bottoms (proxy: MFE≈0 — exit never better than entry)."""
    scored = [t for t in closed
              if t["exit_price"] is not None and t["entry_price"]]
    if len(scored) < 10:
        return {"detected": None, "note": "not enough priced round-trips"}
    chased = 0
    for t in scored:
        move = (t["exit_price"] - t["entry_price"]) / t["entry_price"]
        if t["direction"] == "sell":
            move = -move
        if move < -0.005 and (t["pnl"] or 0) < 0:
            chased += 1
    share = chased / len(scored)
    return {
        "detected": share > 0.45,
        "immediately_adverse_share": round(share, 2),
        "note": "a large share of entries never saw profit — late entries"
        if share > 0.45 else "entry timing shows no strong chase pattern",
    }


def _diag_anchoring(closed: list[dict]) -> dict:
    """Round-number fixation: exits clustered on round price levels."""
    priced = [t for t in closed if t["exit_price"]]
    if len(priced) < 10:
        return {"detected": None, "note": "not enough priced exits"}
    round_hits = 0
    for t in priced:
        p = t["exit_price"]
        scale = 100 if p < 10 else 1 if p < 1000 else 0.1
        frac = (p * scale) % 10
        if min(frac, 10 - frac) < 0.55:  # within ~5% of a round level
            round_hits += 1
    share = round_hits / len(priced)
    return {
        "detected": share > 0.5,
        "round_level_exit_share": round(share, 2),
        "note": "exits cluster on round numbers — level anchoring"
        if share > 0.5 else "no strong round-number clustering",
    }


# ── Harmony adherence comparison (our differentiator) ────────────────────


def adherence_comparison(trades: list[dict], signals: list[dict]) -> dict:
    """For the journal's period, bucket the user's actual trades against
    Harmony's signals on the same instruments:
    - agreed: traded in the signal's direction while it was active
    - overrode: traded against an active signal's direction
    - off_book: traded an instrument with no active signal
    Each bucket carries trade count + realized P&L, plus signals never acted
    on. `signals` rows need: ticker, direction, created_at, expires_at."""
    def norm(s: str) -> str:
        return s.upper().replace("_", "").replace("/", "").replace("-", "").rstrip("+")

    buckets = {"agreed": [], "overrode": [], "off_book": []}
    acted_signal_idx: set[int] = set()
    for t in trades:
        t_inst = norm(t["instrument"])
        match = None
        for idx, s in enumerate(signals):
            if norm(s["ticker"]) != t_inst or s["direction"] not in ("buy", "sell"):
                continue
            start, end = s["created_at"], s.get("expires_at")
            if t["entry_time"] >= start and (end is None or t["entry_time"] <= end):
                match = (idx, s)
                break
        if match is None:
            buckets["off_book"].append(t)
            continue
        idx, s = match
        acted_signal_idx.add(idx)
        buckets["agreed" if t["direction"] == s["direction"] else "overrode"].append(t)

    def stats(rows: list[dict]) -> dict:
        pnls = [t["pnl"] for t in rows if t["pnl"] is not None]
        return {
            "trades": len(rows),
            "realized_pnl": round(sum(pnls), 2) if pnls else 0.0,
            "win_rate": (round(sum(1 for p in pnls if p > 0) / len(pnls), 4)
                         if pnls else None),
        }

    unacted = [s for i, s in enumerate(signals)
               if i not in acted_signal_idx and s["direction"] in ("buy", "sell")]
    return {
        "agreed": stats(buckets["agreed"]),
        "overrode": stats(buckets["overrode"]),
        "off_book": stats(buckets["off_book"]),
        "signals_not_acted_on": len(unacted),
        "note": (
            "Buckets compare your fills against Harmony signals active on the "
            "same instrument at entry time. Diagnostic, not a scorecard."
        ),
    }
