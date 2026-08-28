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

# Per-asset-class analyst profiles (FX-A): fundamentals make no sense on a
# currency pair; equities keep the full team. Mirrors the real engine's
# selected_analysts mapping in real.py — keep the two in sync.
CLASS_ANALYSTS: dict[str, tuple[str, ...]] = {
    "fx": ("technical", "news", "sentiment"),
    "metal": ("technical", "news", "sentiment"),
    "index": ("technical", "news", "sentiment"),
    "crypto": ("technical", "news", "sentiment"),
    "equity": ANALYSTS,
    "option": ANALYSTS,
}

# Plausible stub price ranges + precision per class (authoritative math lives
# in harmony_core.instruments; the stub only needs class-consistent numbers).
CLASS_PRICING = {
    "fx": {"lo": 0.65, "hi": 1.60, "dp": 5, "stop_pct": 0.006, "target_pct": 0.012},
    "metal": {"lo": 1850.0, "hi": 2450.0, "dp": 2, "stop_pct": 0.012, "target_pct": 0.025},
    "crypto": {"lo": 18000.0, "hi": 85000.0, "dp": 2, "stop_pct": 0.05, "target_pct": 0.11},
    "index": {"lo": 3800.0, "hi": 6200.0, "dp": 2, "stop_pct": 0.02, "target_pct": 0.04},
    "equity": {"lo": 20.0, "hi": 500.0, "dp": 2, "stop_pct": 0.06, "target_pct": 0.11},
    "option": {"lo": 0.5, "hi": 40.0, "dp": 2, "stop_pct": 0.25, "target_pct": 0.6},
}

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
}

# The trader reads the research verdict, so its words have to follow it. This
# was one hardcoded bullish line, which meant a bearish run said "Research
# verdict is bullish" and then filed a sell — visible now that the transcript
# puts the ruling and the trader's reasoning next to each other.
_TRADER_REASONING = {
    True: [
        "Research verdict is bullish. Technicals show a demand zone below spot; ",
        "proposing a staged entry with a stop under the 20-day moving average.",
    ],
    False: [
        "Research verdict is bearish. Price is rejecting supply overhead; ",
        "proposing a staged short with a stop above the 20-day moving average.",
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
        timeframe = (config or {}).get("timeframe", "1d")
        as_of = (config or {}).get("as_of", "")
        rounds = overrides.get("max_debate_rounds", 2)
        asset_class = (config or {}).get("asset_class", "equity")
        pricing = CLASS_PRICING.get(asset_class, CLASS_PRICING["equity"])
        analysts = CLASS_ANALYSTS.get(asset_class, ANALYSTS)
        seed = f"{ticker}:{trade_date}"
        if timeframe != "1d":
            # distinct analyses per candle anchor (FX-B as-of semantics)
            seed += f":{timeframe}:{as_of}"
        rng = random.Random(seed)
        price = round(rng.uniform(pricing["lo"], pricing["hi"]), pricing["dp"])
        bullish = rng.random() > 0.35

        yield EngineEvent(
            event="analysis.started",
            data={
                "config": {
                    "provider": "stub",
                    "deep_think_llm": "stub-deep",
                    "quick_think_llm": "stub-quick",
                    "max_debate_rounds": rounds,
                    "asset_class": asset_class,
                    "timeframe": timeframe,
                    "as_of": as_of,
                }
            },
        )

        # ── Analyst team (parallel upstream; sequential is fine for the stub;
        # per-class profile — FX/metal/crypto runs never invoke fundamentals)
        for agent in analysts:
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
        for delta in _TRADER_REASONING[bool(bullish)]:
            await self._beat(0.5)
            yield EngineEvent(event="agent.reasoning", data={"agent": "trader", "delta": delta})
        dp = pricing["dp"]
        stop_off, target_off = pricing["stop_pct"], pricing["target_pct"]
        proposal = TradeProposal(
            direction="buy" if bullish else "sell",
            timing="staged entry over 2 sessions",
            magnitude_pct=round(rng.uniform(2, 6), 1),
            entry_zone=(round(price * (1 - stop_off / 2), dp), round(price, dp)),
            stop_loss=round(price * (1 - stop_off), dp),
            take_profit=round(price * (1 + target_off), dp),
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
