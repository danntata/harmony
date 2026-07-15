import asyncio

from harmony_engine.outputs import PMDecision
from harmony_engine.runner import ANALYSTS, StubRunner


def _collect(ticker: str = "NVDA", date: str = "2026-07-10"):
    async def go():
        return [e async for e in StubRunner(speed=0).run(ticker, date)]

    return asyncio.run(go())


def test_stream_starts_with_analysis_started_and_config():
    events = _collect()
    assert events[0].event == "analysis.started"
    assert "max_debate_rounds" in events[0].data["config"]


def test_all_analysts_complete():
    events = _collect()
    completed = {e.data["agent"] for e in events if e.event == "agent.completed"}
    assert set(ANALYSTS) <= completed
    assert {
        "trader",
        "risk_aggressive",
        "risk_neutral",
        "risk_conservative",
        "portfolio_manager",
    } <= completed


def test_debate_runs_declared_rounds():
    events = _collect()
    rounds = [e.data["round"] for e in events if e.event == "debate.round"]
    assert rounds == [1, 2]


def test_exactly_one_valid_final_decision():
    events = _collect()
    finals = [e for e in events if e.event == "decision.final"]
    assert len(finals) == 1
    data = dict(finals[0].data)
    data.pop("reflection_used")
    PMDecision.model_validate(data)  # raises if the shape drifts


def test_debate_rounds_configurable():
    async def go():
        return [
            e
            async for e in StubRunner(speed=0).run(
                "NVDA", "2026-07-10", config={"max_debate_rounds": 1}
            )
        ]

    events = asyncio.run(go())
    rounds = [e.data["round"] for e in events if e.event == "debate.round"]
    assert rounds == [1]
    started = next(e for e in events if e.event == "analysis.started")
    assert started.data["config"]["max_debate_rounds"] == 1


def test_run_config_allowlist_clamps():
    from harmony_engine.runner import clean_run_config

    assert clean_run_config(None) == {}
    assert clean_run_config({"max_debate_rounds": 9}) == {"max_debate_rounds": 3}
    assert clean_run_config({"llm_provider": "evil", "max_debate_rounds": 2}) == {
        "max_debate_rounds": 2
    }


def _collect_with_config(ticker, config):
    async def go():
        return [
            e async for e in StubRunner(speed=0).run(ticker, "2026-07-15", config=config)
        ]

    return asyncio.run(go())


def test_fx_run_never_invokes_fundamentals():
    # FX-A DoD: an EURUSD run never invokes the Fundamentals Analyst
    events = _collect_with_config("EURUSD", {"asset_class": "fx"})
    started = {e.data["agent"] for e in events if e.event == "agent.started"}
    assert "fundamentals" not in started
    assert {"technical", "news", "sentiment"} <= started
    # equity keeps the full team, unchanged
    events = _collect_with_config("AAPL", {"asset_class": "equity"})
    started = {e.data["agent"] for e in events if e.event == "agent.started"}
    assert "fundamentals" in started


def test_fx_prices_carry_five_decimals():
    # FX-A DoD guard: 1.08523, never 1.09
    events = _collect_with_config("EURUSD", {"asset_class": "fx"})
    proposal = next(e.data["trader"] for e in events if e.event == "trade.proposal")
    for value in (proposal["stop_loss"], proposal["take_profit"], *proposal["entry_zone"]):
        assert value < 2.0, "FX stub price out of pair range"
        assert round(value, 2) != value or str(value).endswith("0"), (
            f"{value} looks 2dp-rounded — the round(2) regression is back"
        )
    # levels must stay coherent for a long after 5dp math
    assert proposal["stop_loss"] < proposal["entry_zone"][0] <= proposal["entry_zone"][1] < proposal["take_profit"]


def test_metal_and_crypto_price_ranges():
    events = _collect_with_config("XAUUSD", {"asset_class": "metal"})
    proposal = next(e.data["trader"] for e in events if e.event == "trade.proposal")
    assert 1500 < proposal["take_profit"] < 3000
    events = _collect_with_config("BTCUSD", {"asset_class": "crypto"})
    proposal = next(e.data["trader"] for e in events if e.event == "trade.proposal")
    assert proposal["take_profit"] > 15000


def test_deterministic_per_ticker_and_date():
    a = [(e.event, e.data) for e in _collect()]
    b = [(e.event, e.data) for e in _collect()]
    assert a == b
