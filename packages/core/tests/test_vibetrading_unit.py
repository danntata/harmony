"""VT-A golden tests: translator, cache key geometry, conviction formula."""

from harmony_core.vibetrading import (
    cache_key,
    cache_ttl_seconds,
    composite_conviction,
    empirical_score,
    parse_run_card,
    translate_signal,
    vt_symbol,
)


def _sig(ticker, timeframe, direction="buy", lo=None, hi=None, sl=None, tp=None):
    return {
        "ticker": ticker, "timeframe": timeframe, "direction": direction,
        "entry_low": lo, "entry_high": hi, "stop_loss": sl, "take_profit": tp,
        "position_size_pct": 2.5,
    }


# ── golden translator cases (addendum DoD set) ──────────────────────────

def test_golden_xauusd_h4():
    cfg = translate_signal(_sig("XAUUSD", "4h", lo=2410.0, hi=2425.0, sl=2395.0, tp=2480.0))
    assert cfg["symbol"] == "XAUUSD"
    assert cfg["strategy"]["market"] == "metal"
    assert cfg["strategy"]["timeframe"] == "4h"
    assert cfg["strategy"]["stop_loss"] == 2395.0
    assert cfg["strategy"]["validation"] == ["monte_carlo", "walk_forward"]


def test_golden_eurusd_h4_and_m15_precision():
    h4 = translate_signal(_sig("EURUSD", "4h", lo=1.08123, hi=1.08523, sl=1.07831, tp=1.09514))
    assert h4["symbol"] == "EURUSD"
    assert h4["strategy"]["market"] == "fx"
    assert h4["strategy"]["entry_zone"] == [1.08123, 1.08523]  # 5dp survives
    m15 = translate_signal(_sig("EURUSD", "15m", lo=1.081, hi=1.085, sl=1.078, tp=1.095))
    assert m15["strategy"]["timeframe"] == "15m"
    # lookback scales down for intraday
    from datetime import date
    h4_days = (date.fromisoformat(h4["end_date"]) - date.fromisoformat(h4["start_date"])).days
    m15_days = (date.fromisoformat(m15["end_date"]) - date.fromisoformat(m15["start_date"])).days
    assert m15_days < h4_days


def test_golden_aapl_d1_and_btcusd_h1():
    aapl = translate_signal(_sig("AAPL", "1d", lo=180.0, hi=185.0, sl=172.0, tp=205.0))
    assert aapl["symbol"] == "AAPL"
    assert aapl["strategy"]["market"] == "equity"
    btc = translate_signal(_sig("BTCUSD", "1h", lo=64000.0, hi=65000.0, sl=61000.0, tp=72000.0))
    assert btc["symbol"] == "BTC/USDT"  # ccxt loader convention
    assert btc["strategy"]["market"] == "crypto"


def test_vt_symbol_edge_cases():
    assert vt_symbol("XAUUSD+") == "XAUUSD"  # broker CFD marker stripped
    assert vt_symbol("ETH-USD") == "ETH/USDT"
    assert vt_symbol("0700.HK") == "0700.HK"


# ── cache key geometry ──────────────────────────────────────────────────

def test_cache_key_stable_and_pip_sensitive():
    base = _sig("XAUUSD", "4h", lo=2410.0, hi=2425.0, sl=2395.0, tp=2480.0)
    assert cache_key(base) == cache_key(dict(base))  # deterministic
    one_pip = dict(base, stop_loss=2395.01)  # one point on gold
    assert cache_key(one_pip) != cache_key(base)
    other_engine = cache_key(base, engine_version="9.9.9")
    assert other_engine != cache_key(base)  # engine bump busts the cache
    assert cache_ttl_seconds("4h") == 4 * 3600
    assert cache_ttl_seconds("1d") == 86400


# ── run card parsing + conviction ───────────────────────────────────────

def test_parse_run_card_tolerates_shapes():
    nested = parse_run_card({
        "metrics": {"win_rate": 0.62, "expectancy": 0.31, "max_drawdown_pct": 12.5},
        "validation": {"monte_carlo": {"confidence": 78}, "walk_forward": {"windows": 4}},
    })
    assert nested["win_rate"] == 0.62
    assert nested["mc_confidence"] == 0.78  # percent normalized
    assert nested["walk_forward"] == {"windows": 4}
    flat = parse_run_card({"win_rate": 58, "mc_confidence": 0.7})
    assert flat["win_rate"] == 0.58
    assert parse_run_card({"totally": "unknown"})["win_rate"] is None  # never raises


def test_conviction_reproducible_from_components():
    metrics = {"win_rate": 0.62, "mc_confidence": 0.78, "max_drawdown_pct": 12.5}
    score, components = composite_conviction(0.74, metrics)
    assert components["formula_version"] == "v1"
    # reproducible from stored components (VT-A DoD)
    emp = components["vt_empirical"]
    w = components["weights"]
    expected = round((0.74 * w["harmony"] + emp * w["empirical"]) / (w["harmony"] + w["empirical"]), 4)
    assert score == expected
    assert empirical_score(metrics) == emp

    # graceful degradation
    score_only_harmony, _ = composite_conviction(0.74, {})
    assert score_only_harmony == 0.74
    none_score, _ = composite_conviction(None, {})
    assert none_score is None
