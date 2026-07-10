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


def test_deterministic_per_ticker_and_date():
    a = [(e.event, e.data) for e in _collect()]
    b = [(e.event, e.data) for e in _collect()]
    assert a == b
