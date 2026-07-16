from datetime import datetime, timezone

from harmony_core.timeframes import (
    bars_expiry,
    due_boundary,
    fx_session_open,
    last_closed_boundary,
    session_status,
)


def utc(*args) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


def test_last_closed_boundary_h4():
    # 4h candles at 00/04/08/12/16/20 UTC (default alignment)
    assert last_closed_boundary(utc(2026, 7, 15, 13, 37), "4h") == utc(2026, 7, 15, 12)
    assert last_closed_boundary(utc(2026, 7, 15, 12, 0), "4h") == utc(2026, 7, 15, 12)
    assert last_closed_boundary(utc(2026, 7, 15, 3, 59), "4h") == utc(2026, 7, 15, 0)


def test_last_closed_boundary_other_frames():
    assert last_closed_boundary(utc(2026, 7, 15, 13, 37), "15m") == utc(2026, 7, 15, 13, 30)
    assert last_closed_boundary(utc(2026, 7, 15, 13, 37), "1h") == utc(2026, 7, 15, 13)
    assert last_closed_boundary(utc(2026, 7, 15, 13, 37), "1d") == utc(2026, 7, 15, 0)


def test_alignment_offset(monkeypatch):
    monkeypatch.setenv("CANDLE_ALIGNMENT_OFFSET_H", "2")  # broker at UTC+2 candles
    assert last_closed_boundary(utc(2026, 7, 15, 13, 37), "4h") == utc(2026, 7, 15, 10)


def test_fx_session_calendar():
    assert fx_session_open(utc(2026, 7, 15, 12))  # Wednesday
    assert not fx_session_open(utc(2026, 7, 17, 23))  # Friday post-close
    assert not fx_session_open(utc(2026, 7, 18, 12))  # Saturday
    assert not fx_session_open(utc(2026, 7, 19, 12))  # Sunday pre-open
    assert fx_session_open(utc(2026, 7, 19, 22))  # Sunday reopen


def test_h4_produces_six_boundaries_per_trading_day():
    # DoD anchor: exactly 6 H4 closes on a weekday, none on Saturday
    wednesday = [
        due_boundary(utc(2026, 7, 15, h, 5), "4h", "fx")
        for h in range(24)
    ]
    assert len([b for b in wednesday if b]) == 6
    saturday = [
        due_boundary(utc(2026, 7, 18, h, 5), "4h", "fx")
        for h in range(24)
    ]
    assert not any(saturday)


def test_due_boundary_tolerance_and_equity_weekend():
    # 45 minutes after an H4 close → no longer "just closed"
    assert due_boundary(utc(2026, 7, 15, 12, 45), "4h", "fx") is None
    # equities don't fire on Saturday daily close either
    assert due_boundary(utc(2026, 7, 18, 0, 5), "1d", "equity") is None


def test_bars_expiry_h4_weekday_vs_weekend_gap():
    # 6 H4 bars from Monday 08:00 = +24h, no weekend crossing
    assert bars_expiry(utc(2026, 7, 13, 8), "4h", "fx") == utc(2026, 7, 14, 8)
    # anchored Friday 16:00 → naive +24h crosses the weekly close → +48h more
    assert bars_expiry(utc(2026, 7, 17, 16), "4h", "fx") == utc(2026, 7, 20, 16)
    # equities keep the naive window
    assert bars_expiry(utc(2026, 7, 17, 16), "4h", "equity") == utc(2026, 7, 18, 16)


def test_session_status_shape():
    rows = session_status(utc(2026, 7, 15, 13))
    assert [r["name"] for r in rows] == ["Sydney", "Tokyo", "London", "New York"]
    active = {r["name"] for r in rows if r["active"]}
    assert active == {"London", "New York"}  # 13:00 UTC overlap
