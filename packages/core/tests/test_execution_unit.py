"""VT-B release-gate tests: no code path can reach live money.

These are the tests the pre-deployment gate greps for — if they weaken,
the gate fails.
"""

import asyncio

import pytest

from harmony_core.execution import (
    OANDA_PRACTICE_HOST,
    LiveModeRejected,
    OandaPracticeBroker,
    StubBroker,
    check_mandate,
    make_broker,
    oanda_instrument,
    position_size_units,
    validate_broker_config,
)


# ── the structural guard ─────────────────────────────────────────────────


def test_practice_host_is_pinned_and_not_live():
    assert "fxpractice" in OANDA_PRACTICE_HOST
    assert "fxtrade" not in OANDA_PRACTICE_HOST


def test_oanda_adapter_talks_only_to_practice_host():
    broker = OandaPracticeBroker(
        {"broker": "oanda_practice", "api_token": "t", "account_ref": "101-001-x"}
    )
    assert broker.base.startswith(OANDA_PRACTICE_HOST)


@pytest.mark.parametrize(
    "config",
    [
        {"broker": "oanda_live"},
        {"broker": "oanda"},
        {"broker": "ibkr"},  # unknown here = denied, even if VT supports it
        {"broker": "oanda_practice", "environment": "live"},
        {"broker": "oanda_practice", "environment": "real"},
        {"broker": "oanda_practice", "host": "https://api-fxtrade.oanda.com"},
        {"broker": "oanda_practice", "base_url": "https://api-fxpractice.oanda.com"},
        {"broker": "oanda_practice", "server": "api-fxtrade.oanda.com"},
        {"broker": "stub", "mode": "production"},
    ],
)
def test_live_mode_configs_rejected(config):
    with pytest.raises(LiveModeRejected):
        validate_broker_config({"environment": "practice", **config})
    with pytest.raises(LiveModeRejected):
        make_broker({"environment": "practice", **config})


def test_paper_configs_accepted():
    validate_broker_config({"broker": "stub", "environment": "practice"})
    validate_broker_config(
        {"broker": "oanda_practice", "environment": "demo",
         "api_token": "tok-live-looking-value-ok", "account_ref": "101-001-x"}
    )


# ── mandate gate (fail-closed) ───────────────────────────────────────────


MANDATE = {
    "allowed_instruments": ["EURUSD", "XAU_USD"],
    "max_units_per_order": 10000,
    "max_total_exposure_usd": 50000,
    "max_trades_per_day": 5,
}


def _check(**over):
    mandate = over.pop("mandate", MANDATE)
    args = dict(instrument="EURUSD", units=5000, notional_usd=5400,
                open_exposure_usd=0, trades_today=0, halted=False)
    args.update(over)
    return check_mandate(mandate, **args)


def test_mandate_allows_in_bounds_order():
    assert _check() is None
    assert _check(instrument="XAUUSD") is None  # whitelist normalizes format


def test_mandate_denies_out_of_bounds():
    assert "whitelist" in _check(instrument="GBPJPY")
    assert "per-order limit" in _check(units=20000)
    assert "exposure" in _check(open_exposure_usd=48000)
    assert "cap" in _check(trades_today=5)
    assert "kill switch" in _check(halted=True)


def test_empty_mandate_denies_everything():
    assert _check(mandate={}) is not None  # fail closed


# ── sizing + symbols + stub determinism ──────────────────────────────────


def test_oanda_instrument_mapping():
    assert oanda_instrument("EURUSD") == "EUR_USD"
    assert oanda_instrument("XAUUSD") == "XAU_USD"
    assert oanda_instrument("EUR_USD") == "EUR_USD"
    assert oanda_instrument("USDJPY+") == "USD_JPY"


def test_position_sizing_risks_the_right_amount():
    # $100k balance, 1% risk, 50-pip stop on EURUSD → $1000 / 0.0050 = 200k units
    units = position_size_units("EURUSD", 1.0850, 100000, 1.0, 0.0050)
    assert units == 200000
    assert position_size_units("EURUSD", 1.0850, 100000, 1.0, 0) == 0


def test_stub_broker_fills_deterministically():
    async def go():
        broker = StubBroker()
        a = await broker.place_order("EUR_USD", 5000, 1.0850, idempotency_key="k1")
        b = await broker.place_order("EUR_USD", 5000, 1.0850, idempotency_key="k1")
        c = await broker.place_order("EUR_USD", 5000, 1.0850, idempotency_key="k2")
        return a, b, c

    a, b, c = asyncio.run(go())
    assert a.status == "filled" and a.fill_price is not None
    assert (a.fill_price, a.broker_txn_id) == (b.fill_price, b.broker_txn_id)
    assert c.broker_txn_id != a.broker_txn_id
    assert abs(a.fill_price - 1.0850) < 0.001  # slippage is pip-scale
