"""Strategy Lab backtest simulation (docs/07 module 8).

The engine (stub or real) is asked for a decision per (ticker, rebalance
date); the portfolio holds equal weights in tickers rated ≥ min_rating,
rebalancing at the strategy cadence, cash when nothing qualifies. Valuation
runs on daily candle closes; SPY is the benchmark over the same window.

The framework's own date-fidelity handling applies on real runs (it analyzes
"as of" the given date); the stub is deterministic per (ticker, date).
"""

from datetime import date, datetime, timedelta

CADENCE_DAYS = {"weekly": 7, "monthly": 30}
DEFAULT_MIN_RATING = 4

# Guardrails (docs/07): ceiling + estimate confirmed by the user pre-run
COST_PER_RUN_ESTIMATE = {"stub": 0.45, "real": 1.50}


def rebalance_dates(start: date, end: date, cadence: str) -> list[date]:
    step = timedelta(days=CADENCE_DAYS.get(cadence, 7))
    out = []
    d = start
    while d <= end:
        out.append(d)
        d += step
    return out


def estimate_cost(n_tickers: int, n_dates: int, mode: str) -> float:
    return round(n_tickers * n_dates * COST_PER_RUN_ESTIMATE.get(mode, 1.5), 2)


def _close_on(candles: list[dict], on: date) -> float | None:
    """Last close at or before `on` (markets close on weekends)."""
    best = None
    iso = on.isoformat()
    for c in candles:
        if c["time"] <= iso:
            best = c["close"]
        else:
            break
    return best


def simulate(
    decisions: dict[tuple[str, str], dict],
    candles_by_ticker: dict[str, list[dict]],
    spy_candles: list[dict],
    dates: list[date],
    end: date,
    min_rating: int = DEFAULT_MIN_RATING,
    start_capital: float = 100_000.0,
) -> dict:
    """decisions: {(ticker, date_iso): {rating, action, confidence}}"""
    equity: list[dict] = []
    trades: list[dict] = []
    value = start_capital

    # a rebalance falling exactly on `end` has no holding window — drop it
    periods = [(a, b) for a, b in zip(dates, dates[1:] + [end]) if a < b]
    for period_start, period_end in periods:
        picks = [
            t for t in candles_by_ticker
            if (decisions.get((t, period_start.isoformat())) or {}).get("rating", 0)
            >= min_rating
        ]
        entry_prices = {
            t: _close_on(candles_by_ticker[t], period_start) for t in picks
        }
        picks = [t for t in picks if entry_prices[t]]

        # daily curve through the period
        day = period_start
        period_return = 0.0
        while day <= period_end:
            if picks:
                rel = [
                    (_close_on(candles_by_ticker[t], day) or entry_prices[t])
                    / entry_prices[t]
                    for t in picks
                ]
                period_return = sum(rel) / len(rel) - 1
            equity.append(
                {"date": day.isoformat(), "value": round(value * (1 + period_return), 2)}
            )
            day += timedelta(days=1)
        value = value * (1 + period_return)

        for t in picks:
            exit_price = _close_on(candles_by_ticker[t], period_end) or entry_prices[t]
            move = (exit_price - entry_prices[t]) / entry_prices[t] * 100
            trades.append(
                {
                    "ticker": t,
                    "entered": period_start.isoformat(),
                    "exited": period_end.isoformat(),
                    "entry": round(entry_prices[t], 2),
                    "exit": round(exit_price, 2),
                    "move_pct": round(move, 2),
                    "rating": decisions[(t, period_start.isoformat())].get("rating"),
                }
            )

    # SPY benchmark, normalized to the same start capital
    spy_start = _close_on(spy_candles, dates[0])
    spy_curve = []
    if spy_start:
        for point in equity:
            spy_close = _close_on(spy_candles, date.fromisoformat(point["date"]))
            if spy_close:
                spy_curve.append(
                    {"date": point["date"],
                     "value": round(start_capital * spy_close / spy_start, 2)}
                )

    peak = start_capital
    max_dd = 0.0
    for point in equity:
        peak = max(peak, point["value"])
        max_dd = max(max_dd, (peak - point["value"]) / peak * 100)

    wins = sum(1 for t in trades if t["move_pct"] > 0)
    return {
        "equity_curve": equity,
        "spy_curve": spy_curve,
        "trades": trades,
        "total_return_pct": round((value - start_capital) / start_capital * 100, 2),
        "spy_return_pct": (
            round((spy_curve[-1]["value"] - start_capital) / start_capital * 100, 2)
            if spy_curve else None
        ),
        "win_rate": round(wins / len(trades) * 100, 1) if trades else None,
        "max_drawdown_pct": round(max_dd, 2),
        "n_trades": len(trades),
    }
