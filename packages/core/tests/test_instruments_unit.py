import pytest

from harmony_core.instruments import (
    LotMath,
    classify,
    decimals_for,
    default_contract_size,
    format_price,
    pip_distance,
    pip_size,
    r_multiple,
)

# FX-A DoD: classify EURUSD, USDJPY, GBPJPY, XAUUSD, XAGUSD, AAPL, 0700.HK,
# BTCUSD, SPX500, and an option symbol correctly.
CLASSIFY_CASES = [
    ("EURUSD", "fx"),
    ("USDJPY", "fx"),
    ("GBPJPY", "fx"),
    ("XAUUSD", "metal"),
    ("XAGUSD", "metal"),
    ("XAUUSD+", "metal"),  # broker CFD marker stripped
    ("AAPL", "equity"),
    ("0700.HK", "equity"),
    ("BTCUSD", "crypto"),
    ("BTC-USD", "crypto"),
    ("ETHUSDT", "crypto"),
    ("SPX500", "index"),
    ("^GSPC", "index"),
    ("AAPL260117C00190000", "option"),
]


@pytest.mark.parametrize("symbol,expected", CLASSIFY_CASES)
def test_classify(symbol, expected):
    assert classify(symbol) == expected


def test_precision_per_class():
    assert decimals_for("EURUSD") == 5  # 1.08523, never 1.09
    assert decimals_for("USDJPY") == 3
    assert decimals_for("GBPJPY") == 3
    assert decimals_for("XAUUSD") == 2
    assert decimals_for("AAPL") == 2
    assert decimals_for("BTCUSD") == 2
    assert decimals_for("DOGEUSD") == 4


def test_format_price_regression_guard():
    # This is the loud-failure guard for the blanket round(2) bug (FX-A):
    assert format_price("EURUSD", 1.085230) == "1.08523"
    assert format_price("EURUSD", 1.085230) != "1.09"
    assert format_price("USDJPY", 157.3042) == "157.304"
    assert format_price("XAUUSD", 2043.2) == "2043.20"


def test_pip_sizes():
    assert pip_size("EURUSD") == 0.0001
    assert pip_size("USDJPY") == 0.01
    assert pip_size("XAUUSD") == 0.01


def test_pip_distance():
    assert pip_distance("EURUSD", 1.08523, 1.08273) == 25.0
    assert pip_distance("USDJPY", 157.30, 157.05) == 25.0
    assert pip_distance("XAUUSD", 2043.20, 2038.00) == 520.0


def test_lot_sizing_against_known_table():
    # Known-good: EURUSD 1.0 lot = 100k units → pip value $10.00
    eurusd = LotMath("EURUSD", default_contract_size("EURUSD"))
    assert eurusd.pip_value_per_lot(1.085) == 10.0
    # risk $100 with a 25-pip stop → 0.4 lots
    assert eurusd.lots_for_risk(100.0, 25.0, 1.085) == 0.4

    # USDJPY: pip 0.01 × 100k = ¥1000/pip per lot
    usdjpy = LotMath("USDJPY", default_contract_size("USDJPY"))
    assert usdjpy.pip_value_per_lot(157.30) == 1000.0

    # XAUUSD: point 0.01 × 100oz = $1/point per lot
    xau = LotMath("XAUUSD", default_contract_size("XAUUSD"))
    assert xau.pip_value_per_lot(2043.20) == 1.0
    # risk $260 with a 520-point stop → 0.5 lots
    assert xau.lots_for_risk(260.0, 520.0, 2043.20) == 0.5


def test_r_multiple():
    assert r_multiple(entry=1.0850, stop=1.0825, exit_price=1.0900, direction="buy") == 2.0
    assert r_multiple(entry=157.30, stop=157.80, exit_price=156.30, direction="sell") == 2.0
    assert r_multiple(entry=100, stop=95, exit_price=97.5, direction="buy") == -0.5
    with pytest.raises(ValueError):
        r_multiple(1.0, 1.0, 1.1, "buy")
