"""Real TradingAgents runner: LangGraph astream_events → our event taxonomy.

Mirrors the framework's propagate() faithfully (pending-reflection resolution
before the run, state log + memory-log append after) but executes the graph
with astream_events so every node entry/exit and token delta becomes a typed
event (docs/03 §3.4, docs/08 §8.1).

NODE_AGENTS below is the ONLY coupling to upstream graph topology. The
contract test (tests/test_real_contract.py) instantiates the real graph and
fails on any unmapped node, so upstream renames are caught at bump time.

Checkpoint resume and typed structured-output parsing are the next Phase 1
tasks (TASKS.md); until then decision.final carries the raw decision text.

Requires: pip install "harmony-engine[real]" (ENGINE_REAL=1 worker build arg)
plus ALPHA_VANTAGE_API_KEY and the configured LLM provider key.
"""

import asyncio
import logging
import os
from collections.abc import AsyncIterator

from .events import EngineEvent

log = logging.getLogger("harmony.engine.real")

# Node-name → (agent id, team) — agent ids match the stub and the web pipeline.
NODE_AGENTS: dict[str, tuple[str, str]] = {
    "Market Analyst": ("technical", "analyst"),
    "Sentiment Analyst": ("sentiment", "analyst"),
    "News Analyst": ("news", "analyst"),
    "Fundamentals Analyst": ("fundamentals", "analyst"),
    "Bull Researcher": ("bull", "researcher"),
    "Bear Researcher": ("bear", "researcher"),
    "Research Manager": ("research_manager", "researcher"),
    "Trader": ("trader", "trader"),
    "Aggressive Analyst": ("risk_aggressive", "risk"),
    "Neutral Analyst": ("risk_neutral", "risk"),
    "Conservative Analyst": ("risk_conservative", "risk"),
    "Portfolio Manager": ("portfolio_manager", "pm"),
}

# Plumbing nodes that never surface in the UI.
INTERNAL_NODE_PREFIXES = ("__", "Msg Clear", "tools_")

# Flush reasoning buffers at this size: keeps analysis_events row count sane
# (~200 chars/event) while the UI still reads as live streaming.
FLUSH_AT = 200
DELTA_CAP = 500


def _chunk_text(chunk) -> str:
    """AIMessageChunk.content is a str (OpenAI) or content-block list (Anthropic)."""
    content = getattr(chunk, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") in (None, "text")
        )
    return ""


class RealRunner:
    def __init__(self) -> None:
        try:
            from tradingagents.default_config import DEFAULT_CONFIG
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "ENGINE_MODE=real but the tradingagents package is not installed. "
                "Rebuild the worker image with ENGINE_REAL=1 (compose build arg)."
            ) from exc

        config = DEFAULT_CONFIG.copy()
        config["llm_provider"] = os.environ.get("LLM_PROVIDER", "anthropic")
        config["deep_think_llm"] = os.environ.get("DEEP_THINK_LLM", "claude-fable-5")
        config["quick_think_llm"] = os.environ.get(
            "QUICK_THINK_LLM", "claude-haiku-4-5-20251001"
        )
        config["max_debate_rounds"] = int(os.environ.get("MAX_DEBATE_ROUNDS", "2"))
        # Resume support lands with the checkpoint task (TASKS.md phase 1).
        config["checkpoint_enabled"] = False
        self.config = config

    # Per-class analyst profiles (FX-A) — keep in sync with runner.CLASS_ANALYSTS.
    # Framework analyst names: market=technical, social=sentiment.
    CLASS_SELECTED_ANALYSTS: dict[str, tuple[str, ...]] = {
        "fx": ("market", "news", "social"),
        "metal": ("market", "news", "social"),
        "index": ("market", "news", "social"),
        "crypto": ("market", "news", "social"),
        "equity": ("market", "social", "news", "fundamentals"),
        "option": ("market", "social", "news", "fundamentals"),
    }
    # Per-class reflection benchmark (framework's benchmark_ticker override,
    # verified key in DEFAULT_CONFIG). FX/metals grade vs DXY per the FX-A
    # spec — an XAUUSD reflection must never reference SPY. None = leave the
    # framework's suffix-map auto-detection alone (equities).
    CLASS_BENCHMARK: dict[str, str | None] = {
        "fx": "DX-Y.NYB", "metal": "DX-Y.NYB", "crypto": "BTC-USD",
        "equity": None, "index": None, "option": None,
    }

    # Central-bank / macro query fragments per currency (FX-A news context)
    CURRENCY_MACRO = {
        "USD": ["Federal Reserve interest rate policy", "US CPI inflation", "US nonfarm payrolls"],
        "EUR": ["ECB interest rate policy", "eurozone CPI inflation", "eurozone PMI"],
        "GBP": ["Bank of England rate policy", "UK CPI inflation"],
        "JPY": ["Bank of Japan policy", "Japan inflation yield curve control"],
        "CHF": ["Swiss National Bank policy"],
        "AUD": ["RBA rate policy", "Australia CPI"],
        "NZD": ["RBNZ rate policy"],
        "CAD": ["Bank of Canada rate policy", "Canada CPI"],
    }
    METAL_MACRO = ["US real yields", "DXY dollar index", "safe haven gold flows"]

    def _class_news_queries(self, asset_class: str, ticker: str) -> list[str]:
        symbol = ticker.upper().rstrip("+")
        if asset_class == "fx" and len(symbol) >= 6:
            base, quote = symbol[:3], symbol[3:6]
            queries = [f"{base}/{quote} exchange rate outlook",
                       f"{base} {quote} rate differential"]
            for ccy in (base, quote):
                queries += self.CURRENCY_MACRO.get(ccy, [])
            return queries
        if asset_class == "metal":
            return [f"{symbol[:3]} spot price outlook", *self.METAL_MACRO]
        if asset_class == "crypto":
            return [f"{symbol} outlook", "bitcoin ETF flows", "crypto regulation"]
        return []

    def _build_graph(self, asset_class: str = "equity", ticker: str = ""):
        from tradingagents.graph.trading_graph import TradingAgentsGraph

        from .patches import apply_engine_patches

        apply_engine_patches()  # idempotent; fx-precision fix (docs/engine-patches.md)

        selected = self.CLASS_SELECTED_ANALYSTS.get(
            asset_class, self.CLASS_SELECTED_ANALYSTS["equity"]
        )
        benchmark = self.CLASS_BENCHMARK.get(asset_class)
        config = dict(self.config)
        if benchmark:
            config["benchmark_ticker"] = benchmark
        extra_queries = self._class_news_queries(asset_class, ticker)
        if extra_queries:
            config["global_news_queries"] = [
                *config.get("global_news_queries", []), *extra_queries,
            ]
        return TradingAgentsGraph(selected_analysts=selected, config=config)

    async def run(
        self, ticker: str, trade_date: str, config: dict | None = None
    ) -> AsyncIterator[EngineEvent]:
        from .runner import clean_run_config

        # Trusted keys come from the tenant's admin-set LLM config (worker
        # merges them in); the user-facing allowlist stays clean_run_config.
        asset_class = "equity"
        if config:
            asset_class = config.get("asset_class", "equity")
            for key in ("llm_provider", "deep_think_llm", "quick_think_llm"):
                if config.get(key):
                    self.config[key] = config[key]
        self.config.update(clean_run_config(config))

        # FX-B: expose the run's timeframe/as-of to the patched data fetch
        from .patches import run_context

        context_token = run_context.set({
            "timeframe": (config or {}).get("timeframe", "1d"),
            "as_of": (config or {}).get("as_of", ""),
        })
        ta = await asyncio.to_thread(self._build_graph, asset_class, ticker)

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

        # ── pre-run: same steps as propagate() ──────────────────────────
        ta.ticker = ticker
        # Resolves realized returns for past decisions and injects reflections
        # into the PM prompt — the self-learning loop must survive our bypass.
        await asyncio.to_thread(ta._resolve_pending_entries, ticker)
        past_context = await asyncio.to_thread(ta.memory_log.get_past_context, ticker)
        instrument_context = await asyncio.to_thread(
            ta.resolve_instrument_context, ticker
        )
        if asset_class == "option":
            from .options import build_option_context, parse_occ

            spec = parse_occ(ticker)
            if spec:
                option_context = await asyncio.to_thread(build_option_context, spec)
                instrument_context = f"{instrument_context}\n\n{option_context}".strip()
        init_state = ta.propagator.create_initial_state(
            ticker,
            trade_date,
            past_context=past_context,
            instrument_context=instrument_context,
        )
        graph_config = ta.propagator.get_graph_args().get("config", {})

        # ── the run: node events + token deltas ─────────────────────────
        buffers: dict[str, str] = {}
        last_text: dict[str, str] = {}
        debate_round = 0
        final_state: dict | None = None

        async for ev in ta.graph.astream_events(
            init_state, config=graph_config, version="v2"
        ):
            kind = ev.get("event")
            name = ev.get("name", "")
            node = (ev.get("metadata") or {}).get("langgraph_node") or name

            if kind == "on_chain_start" and name in NODE_AGENTS:
                agent, team = NODE_AGENTS[name]
                if name == "Bull Researcher":
                    debate_round += 1
                yield EngineEvent(
                    event="agent.started", data={"agent": agent, "team": team}
                )

            elif kind == "on_chat_model_stream" and node in NODE_AGENTS:
                agent, _ = NODE_AGENTS[node]
                buffers[agent] = buffers.get(agent, "") + _chunk_text(
                    ev.get("data", {}).get("chunk")
                )
                if len(buffers[agent]) >= FLUSH_AT:
                    delta = buffers.pop(agent)[:DELTA_CAP]
                    last_text[agent] = delta
                    yield EngineEvent(
                        event="agent.reasoning", data={"agent": agent, "delta": delta}
                    )

            elif kind == "on_chain_end":
                if name in NODE_AGENTS:
                    agent, _ = NODE_AGENTS[name]
                    if buffers.get(agent):
                        delta = buffers.pop(agent)[:DELTA_CAP]
                        last_text[agent] = delta
                        yield EngineEvent(
                            event="agent.reasoning",
                            data={"agent": agent, "delta": delta},
                        )
                    yield EngineEvent(
                        event="agent.completed",
                        data={"agent": agent, "summary": last_text.get(agent, "")},
                    )
                    if name == "Bear Researcher":
                        yield EngineEvent(
                            event="debate.round",
                            data={
                                "round": debate_round,
                                "of": self.config["max_debate_rounds"],
                                "bull_summary": last_text.get("bull", ""),
                                "bear_summary": last_text.get("bear", ""),
                            },
                        )
                elif name == "LangGraph" and isinstance(ev.get("data", {}).get("output"), dict):
                    final_state = ev["data"]["output"]

        if final_state is None:
            raise RuntimeError("graph stream ended without a final state")

        # ── final domain events (typed parsing is the next Phase 1 task) ─
        if final_state.get("investment_debate_state", {}).get("judge_decision"):
            yield EngineEvent(
                event="debate.verdict",
                data={
                    "research_manager": {
                        "raw": str(final_state["investment_debate_state"]["judge_decision"])
                    }
                },
            )
        if final_state.get("investment_plan"):
            yield EngineEvent(
                event="trade.proposal",
                data={"trader": {"raw": str(final_state["investment_plan"])}},
            )
        risk_state = final_state.get("risk_debate_state", {})
        if risk_state.get("judge_decision"):
            yield EngineEvent(
                event="risk.assessment",
                data={"verdict": str(risk_state["judge_decision"])[:DELTA_CAP]},
            )
        yield EngineEvent(
            event="decision.final",
            data={
                "raw": str(final_state.get("final_trade_decision", "")),
                "reflection_used": bool(past_context),
            },
        )

        # ── post-run: same steps as propagate() so the framework's memory
        # and reflection loop keep working despite the streaming bypass ──
        try:
            ta.curr_state = final_state
            await asyncio.to_thread(ta._log_state, trade_date, final_state)
            await asyncio.to_thread(
                ta.memory_log.store_decision,
                ticker=ticker,
                trade_date=trade_date,
                final_trade_decision=final_state["final_trade_decision"],
            )
        except Exception:  # noqa: BLE001 — memory failures must not kill a done run
            log.exception("post-run memory/log steps failed for %s %s", ticker, trade_date)
        finally:
            run_context.reset(context_token)
