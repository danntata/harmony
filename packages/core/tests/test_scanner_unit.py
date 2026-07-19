"""SIH-B: the strategy scanner (Tier 1 of the funnel).

Deterministic — synthetic candles control each scenario so the ranking is
provable. The core DoD: a market sitting at its key level outranks one far
from every level.
"""

from datetime import datetime, timezone

from harmony_core.scanner import (
    DEFAULT_SCAN_UNIVERSE,
    match_score,
    scan,
    scan_applicability,
    structural_levels,
)

# A London-session UTC moment (07–16 UTC) on a weekday, for session scoring.
LONDON_NOON = datetime(2026, 7, 15, 12, 0, tzinfo=timezone.utc)

LEVEL_SPEC = {
    "key_levels": ["previous_day_high", "previous_day_low", "weekly_open"],
    "applicable_classes": ["fx", "metal", "index"],
    "applicable_sessions": ["london"],
    "direction_bias": "htf_trend",
    "entry_logic": "level_interaction",
}


def _candles(closes: list[float], high_pad=0.001, low_pad=0.001) -> list[dict]:
    """Daily OHLC from a close series; open=prev close, wicks padded."""
    out = []
    for i, c in enumerate(closes):
        o = closes[i - 1] if i else c
        hi = max(o, c) * (1 + high_pad)
        lo = min(o, c) * (1 - low_pad)
        out.append({"time": f"2026-06-{i+1:02d}", "open": o, "high": hi,
                    "low": lo, "close": c})
    return out


def test_structural_levels_from_candles():
    candles = _candles([1.10 + i * 0.001 for i in range(25)])
    lv = structural_levels(candles)
    assert set(lv) >= {"previous_day_high", "previous_day_low", "daily_open",
                       "weekly_open", "previous_week_high", "previous_week_low",
                       "monthly_open"}
    # yesterday's high is the previous_day_high
    assert lv["previous_day_high"] == candles[-2]["high"]


def test_market_at_its_level_outranks_one_far_away():
    # AT-LEVEL: today's close sits on yesterday's high
    closes = [1.1000 + i * 0.0002 for i in range(24)]
    at = _candles(closes)
    at[-1]["close"] = at[-2]["high"]  # price returns to the previous day high
    at_m = match_score(LEVEL_SPEC, "EURUSD", at, LONDON_NOON)

    # FAR: today's close nowhere near any recent level (big gap down)
    far = _candles([1.2000 + i * 0.0002 for i in range(23)] + [1.0500])
    far_m = match_score(LEVEL_SPEC, "GBPUSD", far, LONDON_NOON)

    assert at_m["applicable"] and far_m["applicable"]
    assert at_m["score"] > far_m["score"]
    assert "previous_day_high" in at_m["at_levels"]
    assert any("previous day high" in r for r in at_m["reasons"])
    # London session credited on both (session-level component)
    assert any("london session active" in r for r in at_m["reasons"])


def test_class_gate_excludes_inapplicable_markets():
    # an equity ticker against an fx/metal/index spec → not applicable
    m = match_score(LEVEL_SPEC, "AAPL", _candles([150 + i for i in range(24)]), LONDON_NOON)
    assert m["applicable"] is False
    assert m["score"] == 0.0


def test_scan_ranks_universe_and_skips_inapplicable():
    # single-level, flat-bias spec so ranking is driven purely by proximity
    spec = {"key_levels": ["previous_day_high"],
            "applicable_classes": ["fx", "metal", "index"],
            "applicable_sessions": ["london"], "direction_bias": "level_type"}
    # EURUSD: oscillates, today returns exactly to yesterday's high (a hit)
    eur = _candles([1.10 + (0.004 if i % 2 else 0) for i in range(24)])
    eur[-1]["close"] = eur[-2]["high"]
    # USDJPY: oscillates, today sits well BELOW yesterday's high (no hit)
    jpy = _candles([150 + (0.5 if i % 2 else 0) for i in range(23)] + [148.5])
    candles_by = {"EURUSD": eur, "USDJPY": jpy,
                  "AAPL": _candles([150 + i for i in range(24)])}
    ranked = scan(spec, ["EURUSD", "USDJPY", "AAPL"], candles_by, LONDON_NOON)
    tickers = [r["ticker"] for r in ranked]
    assert "AAPL" not in tickers                 # class-gated out
    assert tickers[0] == "EURUSD"                 # at its level → top
    assert ranked[0]["score"] > ranked[-1]["score"]
    assert all(ranked[i]["score"] >= ranked[i+1]["score"] for i in range(len(ranked)-1))


def test_applicability_guard():
    fx_only_universe = ["EURUSD", "GBPUSD", "XAUUSD"]
    equity_spec = {"applicable_classes": ["equity"], "key_levels": ["previous_day_high"]}
    err = scan_applicability(equity_spec, fx_only_universe)
    assert err and "equity" in err
    # a class-agnostic spec fits anything
    assert scan_applicability({"applicable_classes": []}, fx_only_universe) is None
    # a matching spec is allowed
    assert scan_applicability(LEVEL_SPEC, fx_only_universe) is None


def test_default_universe_spans_classes():
    from harmony_core.instruments import classify
    classes = {classify(t) for t in DEFAULT_SCAN_UNIVERSE}
    assert {"fx", "metal", "index", "crypto", "equity"} <= classes
    assert len(DEFAULT_SCAN_UNIVERSE) >= 20
