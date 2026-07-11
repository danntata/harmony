import asyncio
import os
import random
from collections.abc import AsyncIterator
from typing import Protocol

from .events import EngineEvent
from .outputs import PMDecision, ResearchVerdict, TradeProposal


class Runner(Protocol):
    def run(
        self, ticker: str, trade_date: str, config: dict | None = None
    ) -> AsyncIterator[EngineEvent]: ...


# Per-request overrides accepted from the API (validated allowlist; everything
# else stays env/tenant configuration).
ALLOWED_RUN_CONFIG = {"max_debate_rounds"}


def clean_run_config(config: dict | None) -> dict:
    cleaned = {}
    if config and isinstance(config.get("max_debate_rounds"), int):
        cleaned["max_debate_rounds"] = max(1, min(3, config["max_debate_rounds"]))
    return cleaned


def get_runner(mode: str | None = None) -> Runner:
    mode = mode or os.environ.get("ENGINE_MODE", "stub")
    if mode == "stub":
        return StubRunner()
    if mode == "real":
        from .real import RealRunner

        return RealRunner()
    raise ValueError(f"Unknown ENGINE_MODE: {mode!r} (expected 'stub' or 'real')")


ANALYSTS = ("fundamentals", "sentiment", "news", "technical")

_REASONING = {
    "fundamentals": [
        "Pulling the last four quarterly filings; revenue growth is accelerating while ",
        "gross margin expanded for a sixth straight quarter. Free cash flow conversion remains strong.",
    ],
    "sentiment": [
        "Social volume is elevated at 2.3x the 30-day average; ",
        "retail sentiment skews positive but options flow shows hedging into earnings.",
    ],
    "news": [
        "Three material headlines this week; the supply-chain note is the market mover. ",
        "No litigation or regulatory items outstanding.",
    ],
    "technical": [
        "Price is holding above the 20-day with declining sell volume; ",
        "a demand zone sits just below the current level. RSI 61 — room before overbought.",
    ],
    "trader": [
        "Research verdict is bullish. Technicals show a demand zone below spot; ",
        "proposing a staged entry with a stop under the 20-day moving average.",
    ],
}


class StubRunner:
    """Emits a realistic, deterministic-per-ticker fake analysis stream.

    Exercises the full event taxonomy so the API, worker, SSE replay, and UI
    can be built and tested with zero API keys. Speed is wall-clock seconds
    per beat; tests set 0.
    """

    def __init__(self, speed: float | None = None):
        self.speed = (
            speed
            if speed is not None
            else float(os.environ.get("STUB_SPEED", "0.6"))
        )

    async def _beat(self, factor: float = 1.0) -> None:
        if self.speed:
            await asyncio.sleep(self.speed * factor)

    async def run(
        self, ticker: str, trade_date: str, config: dict | None = None
    ) -> AsyncIterator[EngineEvent]:
        overrides = clean_run_config(config)
        rounds = overrides.get("max_debate_rounds", 2)
        rng = random.Random(f"{ticker}:{trade_date}")
        price = round(rng.uniform(20, 500), 2)
        bullish = rng.random() > 0.35

        yield EngineEvent(
            event="analysis.started",
            data={
                "config": {
                    "provider": "stub",
                    "deep_think_llm": "stub-deep",
                    "quick_think_llm": "stub-quick",
                    "max_debate_rounds": rounds,
                }
            },
        )

        # ── Analyst team (parallel upstream; sequential is fine for the stub)
        for agent in ANALYSTS:
            yield EngineEvent(event="agent.started", data={"agent": agent, "team": "analyst"})
            await self._beat()
            for delta in _REASONING[agent]:
                yield EngineEvent(event="agent.reasoning", data={"agent": agent, "delta": delta})
                await self._beat(0.5)
            yield EngineEvent(
                event="agent.completed",
                data={
                    "agent": agent,
                    "summary": "".join(_REASONING[agent]),
                    "tokens": rng.randint(6_000, 30_000),
                    "cost_usd": round(rng.uniform(0.02, 0.18), 4),
                    "latency_ms": rng.randint(9_000, 45_000),
                },
            )

        # ── Researcher debate
        for side in ("bull", "bear"):
            yield EngineEvent(event="agent.started", data={"agent": side, "team": "researcher"})
        for rnd in range(1, rounds + 1):
            await self._beat(1.5)
            yield EngineEvent(
                event="debate.round",
                data={
                    "round": rnd,
                    "of": rounds,
                    "bull_summary": f"{ticker} margins keep expanding; backlog visibility extends four quarters (round {rnd}).",
                    "bear_summary": f"Consensus already prices flawless execution for {ticker}; multiple compression risk (round {rnd}).",
                },
            )
        verdict = ResearchVerdict(
            stance="bullish" if bullish else "bearish",
            conviction=round(rng.uniform(0.55, 0.85), 2),
            bull_points=["margin expansion", "backlog visibility"],
            bear_points=["valuation risk", "capex digestion"],
        )
        yield EngineEvent(event="debate.verdict", data={"research_manager": verdict.model_dump()})
        for side in ("bull", "bear", "research_manager"):
            yield EngineEvent(event="agent.completed", data={"agent": side, "summary": ""})

        # ── Trader
        yield EngineEvent(event="agent.started", data={"agent": "trader", "team": "trader"})
        for delta in _REASONING["trader"]:
            await self._beat(0.5)
            yield EngineEvent(event="agent.reasoning", data={"agent": "trader", "delta": delta})
        proposal = TradeProposal(
            direction="buy" if bullish else "sell",
            timing="staged entry over 2 sessions",
            magnitude_pct=round(rng.uniform(2, 6), 1),
            entry_zone=(round(price * 0.97, 2), round(price * 1.0, 2)),
            stop_loss=round(price * 0.94, 2),
            take_profit=round(price * 1.11, 2),
        )
        yield EngineEvent(event="trade.proposal", data={"trader": proposal.model_dump()})
        yield EngineEvent(event="agent.completed", data={"agent": "trader", "summary": ""})

        # ── Risk team (three perspectives, mirroring the real graph's
        # Aggressive / Neutral / Conservative analysts)
        for risk_agent in ("risk_aggressive", "risk_neutral", "risk_conservative"):
            yield EngineEvent(event="agent.started", data={"agent": risk_agent, "team": "risk"})
            await self._beat(0.5)
            yield EngineEvent(event="agent.completed", data={"agent": risk_agent, "summary": ""})
        yield EngineEvent(
            event="risk.assessment",
            data={
                "volatility": rng.choice(["low", "moderate", "elevated"]),
                "liquidity": "deep",
                "exposure": "within limits",
                "verdict": "approve with reduced size" if rng.random() > 0.5 else "approve",
            },
        )

        # ── Portfolio Manager
        yield EngineEvent(event="agent.started", data={"agent": "portfolio_manager", "team": "pm"})
        await self._beat(1.5)
        decision = PMDecision(
            rating=rng.choice([4, 4, 5, 3]) if bullish else rng.choice([2, 2, 1, 3]),
            action=("buy" if bullish else "sell"),
            confidence=round(rng.uniform(0.6, 0.85), 2),
            thesis_summary=(
                f"{'Durable demand with margin expansion outweighs valuation risk' if bullish else 'Deteriorating momentum and valuation risk outweigh the bull case'}"
                f" for {ticker} over a 2-6 week horizon."
            ),
            key_risks=["macro surprise", "sector rotation"],
            horizon="2-6 weeks",
        )
        yield EngineEvent(
            event="decision.final",
            data={**decision.model_dump(), "reflection_used": False},
        )
        yield EngineEvent(event="agent.completed", data={"agent": "portfolio_manager", "summary": ""})
