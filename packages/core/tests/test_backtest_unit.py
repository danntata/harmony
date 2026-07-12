from datetime import date, timedelta

from harmony_core.backtest import (
    estimate_cost,
    rebalance_dates,
    simulate,
)


def _linear_candles(start: date, days: int, base: float, step: float) -> list[dict]:
    return [
        {"time": (start + timedelta(days=i)).isoformat(), "close": base + i * step}
        for i in range(days)
    ]


START = date(2026, 5, 1)
END = date(2026, 5, 29)


def test_rebalance_dates_and_estimate():
    dates = rebalance_dates(START, END, "weekly")
    assert dates == [START + timedelta(days=7 * i) for i in range(5)]
    assert estimate_cost(3, 5, "stub") == round(3 * 5 * 0.45, 2)
    assert estimate_cost(3, 5, "real") == round(3 * 5 * 1.5, 2)


def test_simulate_rising_market_buy_signal():
    candles = {"AAA": _linear_candles(START - timedelta(days=10), 60, 100, 1)}
    spy = _linear_candles(START - timedelta(days=10), 60, 400, 1)
    dates = rebalance_dates(START, END, "weekly")
    decisions = {("AAA", d.isoformat()): {"rating": 5, "action": "buy"} for d in dates}

    result = simulate(decisions, candles, spy, dates, END)
    # the rebalance landing exactly on END has no holding window
    assert result["n_trades"] == len([d for d in dates if d < END])
    assert result["total_return_pct"] > 0
    assert result["win_rate"] == 100.0
    assert result["max_drawdown_pct"] == 0.0  # monotonic rise
    assert result["spy_return_pct"] is not None
    assert len(result["equity_curve"]) >= 28
    assert result["equity_curve"][0]["value"] == 100_000.0


def test_simulate_no_qualifying_ratings_stays_in_cash():
    candles = {"AAA": _linear_candles(START - timedelta(days=10), 60, 100, -0.5)}
    spy = _linear_candles(START - timedelta(days=10), 60, 400, 1)
    dates = rebalance_dates(START, END, "weekly")
    decisions = {("AAA", d.isoformat()): {"rating": 2, "action": "sell"} for d in dates}

    result = simulate(decisions, candles, spy, dates, END)
    assert result["n_trades"] == 0
    assert result["total_return_pct"] == 0.0  # cash all the way
    assert result["win_rate"] is None
