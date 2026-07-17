"""Shadow Account core: parser, four bias diagnostics, adherence buckets."""

from datetime import datetime, timedelta, timezone

from harmony_core.shadow import (
    adherence_comparison,
    build_profile,
    detect_columns,
    parse_journal,
)

T0 = datetime(2026, 5, 1, 9, 0, tzinfo=timezone.utc)


def _csv(rows: list[str], header: str) -> str:
    return header + "\n" + "\n".join(rows) + "\n"


def test_parse_generic_export_and_warnings():
    text = _csv(
        [
            "EURUSD,buy,10000,1.0850,1.0900,2026-05-01 09:00:00,2026-05-02 10:00:00,50.0",
            "XAUUSD,sell,5,2400.0,2380.0,2026-05-03 09:00:00,2026-05-03 15:00:00,100.0",
            "GARBAGE,,,,,,,",  # unparseable row → warning, not an exception
        ],
        "symbol,side,units,entry,exit,open_time,close_time,pnl",
    )
    trades, warnings = parse_journal(text)
    assert len(trades) == 2 and len(warnings) == 1
    assert trades[0]["instrument"] == "EURUSD" and trades[0]["pnl"] == 50.0
    assert trades[1]["direction"] == "sell"


def test_parse_mt_style_columns_and_derived_pnl():
    # MT-style: Type/Volume/Price, no explicit pnl → derived from prices
    text = _csv(
        ["USDJPY,short,20000,157.50,157.00,2026.05.01 09:00:00,2026.05.01 12:00:00"],
        "Pair,Type,Volume,Open Price,Close Price,Open Time,Close Time",
    )
    trades, warnings = parse_journal(text)
    assert not warnings
    assert trades[0]["pnl"] == 10000.0  # (157.0-157.5) * -20000


def test_detect_columns_requires_core_fields():
    assert "instrument" in detect_columns(["Symbol", "Side", "Entry", "Date"])
    trades, warnings = parse_journal("foo,bar\n1,2\n")
    assert trades == [] and "required column" in warnings[0]


def _trade(instrument="EURUSD", direction="buy", pnl=10.0, entry_offset_h=0,
           holding_h=24.0, entry_price=1.0, exit_price=None):
    entry = T0 + timedelta(hours=entry_offset_h)
    return {
        "instrument": instrument, "direction": direction, "units": 1000,
        "entry_price": entry_price,
        "exit_price": exit_price if exit_price is not None
        else entry_price * (1 + (0.01 if pnl >= 0 else -0.01)),
        "entry_time": entry, "exit_time": entry + timedelta(hours=holding_h),
        "pnl": pnl,
    }


def test_disposition_effect_detected():
    trades = (
        [_trade(pnl=10, holding_h=6, entry_offset_h=i * 24) for i in range(5)]
        + [_trade(pnl=-10, holding_h=120, entry_offset_h=i * 24 + 12) for i in range(5)]
    )
    diag = build_profile(trades)["diagnostics"]["disposition_effect"]
    assert diag["detected"] is True
    assert diag["avg_loser_holding_days"] > diag["avg_winner_holding_days"]


def test_overtrading_revenge_pattern_detected():
    trades = []
    for i in range(12):  # loss, then re-entry 30 minutes later
        trades.append(_trade(pnl=-5, entry_offset_h=i * 12, holding_h=1))
        trades.append(_trade(pnl=2, entry_offset_h=i * 12 + 1.5, holding_h=1))
    diag = build_profile(trades)["diagnostics"]["overtrading"]
    assert diag["detected"] is True
    assert diag["reentries_within_2h_of_a_loss"] >= 3


def test_momentum_chasing_detected_on_adverse_entries():
    trades = [_trade(pnl=-8, entry_price=100.0, exit_price=98.5,
                     entry_offset_h=i * 24) for i in range(12)]
    diag = build_profile(trades)["diagnostics"]["momentum_chasing"]
    assert diag["detected"] is True


def test_anchoring_detected_on_round_exits():
    trades = [_trade(pnl=5, entry_price=103.3, exit_price=110.0,
                     entry_offset_h=i * 24) for i in range(12)]
    diag = build_profile(trades)["diagnostics"]["anchoring"]
    assert diag["detected"] is True


def test_profile_stats_and_drawdown():
    trades = [_trade(pnl=100, entry_offset_h=0), _trade(pnl=-40, entry_offset_h=24),
              _trade(pnl=-40, entry_offset_h=48), _trade(pnl=60, entry_offset_h=72)]
    p = build_profile(trades)
    assert p["closed"] == 4 and p["win_rate"] == 0.5
    assert p["pnl_total"] == 80.0 and p["max_drawdown"] == 80.0
    assert p["pnl_ratio"] == 2.0  # avg win 80 / avg loss 40


def test_adherence_buckets():
    signals = [
        {"ticker": "EURUSD", "direction": "buy",
         "created_at": T0 - timedelta(days=1), "expires_at": T0 + timedelta(days=30)},
        {"ticker": "XAU_USD", "direction": "sell",
         "created_at": T0 - timedelta(days=1), "expires_at": T0 + timedelta(days=30)},
        {"ticker": "GBPUSD", "direction": "buy",
         "created_at": T0 - timedelta(days=1), "expires_at": T0 + timedelta(days=30)},
    ]
    trades = [
        _trade(instrument="EURUSD", direction="buy", pnl=50),     # agreed
        _trade(instrument="XAUUSD", direction="buy", pnl=-30),    # overrode (sig sell)
        _trade(instrument="USDJPY", direction="sell", pnl=10),    # off book
    ]
    cmp = adherence_comparison(trades, signals)
    assert cmp["agreed"]["trades"] == 1 and cmp["agreed"]["realized_pnl"] == 50.0
    assert cmp["overrode"]["trades"] == 1 and cmp["overrode"]["realized_pnl"] == -30.0
    assert cmp["off_book"]["trades"] == 1
    assert cmp["signals_not_acted_on"] == 1  # GBPUSD never touched
