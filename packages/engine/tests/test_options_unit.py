from datetime import date

from harmony_engine.options import build_option_context, parse_occ


def test_parse_occ():
    spec = parse_occ("AAPL260117C00190000")
    assert spec is not None
    assert spec.underlying == "AAPL"
    assert spec.expiry == date(2026, 1, 17)
    assert spec.right == "C"
    assert spec.strike == 190.0
    assert "call" in spec.label

    put = parse_occ("SPY261218P00500000")
    assert put and put.right == "P" and put.strike == 500.0

    assert parse_occ("EURUSD") is None
    assert parse_occ("AAPL") is None


def test_option_context_references_strike_and_expiry():
    # FX-A DoD: the decision must reference strike/expiry — the context block
    # we inject is what makes that structurally possible.
    spec = parse_occ("AAPL260117C00190000")
    context = build_option_context(spec)
    assert "190" in context
    assert "2026-01-17" in context
    assert "option structure" in context
    assert "CALL" in context
