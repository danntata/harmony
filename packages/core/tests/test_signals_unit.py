from datetime import datetime, timedelta, timezone

from harmony_core.signals import _close, _horizon_to_expiry, derive_levels
from harmony_core.models import Signal

NOW = datetime(2026, 7, 11, tzinfo=timezone.utc)


def test_horizon_parsing_takes_upper_bound():
    assert _horizon_to_expiry("2-6 weeks", NOW) == NOW + timedelta(days=42)
    assert _horizon_to_expiry("10 days", NOW) == NOW + timedelta(days=10)
    assert _horizon_to_expiry("1-3 months", NOW) == NOW + timedelta(days=90)
    assert _horizon_to_expiry(None, NOW) == NOW + timedelta(days=30)
    assert _horizon_to_expiry("gibberish", NOW) == NOW + timedelta(days=30)


def test_derive_levels_uses_coherent_proposal():
    proposal = {"entry_zone": [97.0, 100.0], "stop_loss": 94.0, "take_profit": 111.0}
    assert derive_levels("buy", proposal, 100.0) == {
        "entry_low": 97.0, "entry_high": 100.0, "stop_loss": 94.0, "take_profit": 111.0,
    }


def test_derive_levels_falls_back_when_incoherent():
    # stop above entry = incoherent for a long
    proposal = {"entry_zone": [97.0, 100.0], "stop_loss": 105.0, "take_profit": 111.0}
    levels = derive_levels("buy", proposal, 100.0)
    assert levels["stop_loss"] < levels["entry_low"] <= levels["entry_high"] < levels["take_profit"]


def test_derive_levels_mirrors_for_sells():
    levels = derive_levels("sell", {}, 100.0)
    assert levels["take_profit"] < levels["entry_low"]  # short profits below
    assert levels["stop_loss"] > levels["entry_high"]  # short stops above


def test_close_outcomes():
    long_sig = Signal(direction="buy", price_at_signal=100.0)
    _close(long_sig, "triggered", 111.0, NOW)
    assert long_sig.outcome == "win" and long_sig.realized_move_pct == 11.0

    short_sig = Signal(direction="sell", price_at_signal=100.0)
    _close(short_sig, "triggered", 89.0, NOW)
    assert short_sig.outcome == "win" and short_sig.realized_move_pct == 11.0

    flat = Signal(direction="buy", price_at_signal=100.0)
    _close(flat, "expired", 100.5, NOW)
    assert flat.outcome == "neutral"
