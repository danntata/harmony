"""Real TradingAgents runner.

Scaffold status: runs a full analysis via propagate() and emits coarse
events (start, per-report completions, final decision). The node-by-node
LangGraph stream bridge (NODE_EVENT_MAP, docs/08 §8.1) replaces the
propagate() call in the next iteration.

Requires: pip install "harmony-engine[real]" (ENGINE_REAL=1 in the worker
image build) plus ALPHA_VANTAGE_API_KEY and the configured LLM provider key.
"""

import asyncio
import os
from collections.abc import AsyncIterator

from .events import EngineEvent

REPORT_FIELDS = {
    "market_report": "technical",
    "sentiment_report": "sentiment",
    "news_report": "news",
    "fundamentals_report": "fundamentals",
}


class RealRunner:
    def __init__(self) -> None:
        try:
            from tradingagents.default_config import DEFAULT_CONFIG
            from tradingagents.graph.trading_graph import TradingAgentsGraph
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "ENGINE_MODE=real but the tradingagents package is not installed. "
                "Rebuild the worker image with ENGINE_REAL=1 (compose build arg)."
            ) from exc

        config = DEFAULT_CONFIG.copy()
        config["llm_provider"] = os.environ.get("LLM_PROVIDER", "anthropic")
        config["deep_think_llm"] = os.environ.get("DEEP_THINK_LLM", "claude-fable-5")
        config["quick_think_llm"] = os.environ.get("QUICK_THINK_LLM", "claude-haiku-4-5-20251001")
        config["max_debate_rounds"] = int(os.environ.get("MAX_DEBATE_ROUNDS", "2"))
        config["checkpoint_enabled"] = True
        self.config = config
        self.graph = TradingAgentsGraph(config=config)

    async def run(self, ticker: str, trade_date: str) -> AsyncIterator[EngineEvent]:
        yield EngineEvent(
            event="analysis.started",
            data={
                "config": {
                    "provider": self.config["llm_provider"],
                    "deep_think_llm": self.config["deep_think_llm"],
                    "quick_think_llm": self.config["quick_think_llm"],
                    "max_debate_rounds": self.config["max_debate_rounds"],
                }
            },
        )

        # propagate() is synchronous and long-running — keep the event loop free.
        final_state, decision = await asyncio.to_thread(
            self.graph.propagate, ticker, trade_date
        )

        for field, agent in REPORT_FIELDS.items():
            report = final_state.get(field)
            if report:
                yield EngineEvent(
                    event="agent.completed",
                    data={"agent": agent, "summary": str(report)},
                )
        if final_state.get("judge_decision"):
            yield EngineEvent(
                event="debate.verdict",
                data={"research_manager": {"raw": str(final_state["judge_decision"])}},
            )
        if final_state.get("investment_plan"):
            yield EngineEvent(
                event="trade.proposal",
                data={"trader": {"raw": str(final_state["investment_plan"])}},
            )
        yield EngineEvent(
            event="decision.final",
            data={"raw": str(decision), "reflection_used": True},
        )
