from harmony_core.market import _pct, _returns, alpha_for


def test_alpha_convention_long_and_short():
    # long: beat SPY by 3
    assert alpha_for("buy", 8.0, 5.0) == 3.0
    # short that made 4% while SPY rose 5%: benchmark is -SPY → alpha 9
    assert alpha_for("sell", 4.0, 5.0) == 9.0
    # short that made 4% while SPY fell 6%: shorting was easy → alpha -2
    assert alpha_for("sell", 4.0, -6.0) == -2.0


def test_pct_and_returns_guards():
    assert _pct(100, 110) == 10.0
    assert _pct(0, 50) == 0.0  # no divide-by-zero
    candles = [{"close": c} for c in (100, 101, 102, 103, 104, 105)]
    assert round(_returns(candles, 5), 4) == 5.0
    assert _returns(candles, 10) is None  # not enough history
