# 8. TradingAgents Integration Plan

Rule: the framework is wrapped, never forked. All contact happens in `packages/engine` (`harmony_engine`); agent logic stays upstream.

## 8.1 Wrapper: `AnalysisRunner`

```python
# packages/engine/src/harmony_engine/runner.py (shape, not full code)
class AnalysisRunner:
    def __init__(self, tenant_cfg: TenantLLMConfig, keys: ProviderKeys):
        self.config = build_framework_config(tenant_cfg, keys)
        # maps our tenant config → framework config:
        #   llm_provider, deep_think_llm, quick_think_llm,
        #   max_debate_rounds, checkpoint_enabled=True,
        #   provider base_url (Ollama/Azure), alpha_vantage key via
        #   the market-data abstraction (8.4)
        self.graph = TradingAgentsGraph(self.config)

    async def run(self, ticker: str, date: str, emit: EventSink) -> AnalysisResult:
        # Stream LangGraph events node-by-node rather than calling
        # propagate() blind: use the underlying graph's astream_events
        # (checkpointed), translating each node enter/exit + token delta
        # into the typed events of API doc §3.4 via NODE_EVENT_MAP.
        ...
```

**Event bridge.** `NODE_EVENT_MAP` translates LangGraph node names → our event taxonomy (`agent.started`, `agent.reasoning`, `debate.round`, `decision.final`, …). This map is the *only* coupling to upstream graph topology; an upstream rename breaks one table, caught by a contract test that instantiates the graph and asserts every node is mapped (runs in CI against the pinned version, and on every version bump).

**Structured outputs.** Research Manager, Trader, and Portfolio Manager emit structured output (v0.2.4+). `outputs.py` defines the Pydantic models (`ResearchVerdict`, `TradeProposal`, `PMDecision`) and validates the framework's payloads — no regex over free text. Analyst-team outputs remain markdown memos, stored in `agent_outputs.content_md` and rendered by `MemoRenderer`.

## 8.2 Checkpoint resume → UI progress

`checkpoint_enabled: true` persists LangGraph state to per-ticker SQLite. The worker job is idempotent on `analysis_id`:

1. arq retries a crashed job → runner detects an existing checkpoint for (ticker, date, analysis_id thread) → resumes.
2. Emits `checkpoint.resumed {from_node}`; the UI restores the pipeline to that node (all history is already in `analysis_events` anyway).
3. `analyses.current_node` is updated on every node event — cheap progress polling for list views without SSE.

Checkpoint SQLite lives on the shared `engine_state` volume so a resume can land on any worker.

## 8.3 Decision log & reflection loop (the differentiator)

The engine appends every run to `~/.tradingagents/memory/trading_memory.md` and injects realized-return reflections into subsequent Portfolio Manager prompts. We keep that loop intact (same volume, per tenant sub-path so tenants never share memory) and additionally:

- **Nightly `refresh_outcomes` job:** parse new decision-log entries (`decision_log.py`), fetch realized returns raw + alpha vs SPY for matured horizons, upsert `decision_outcomes`.
- **Tenant memory isolation:** `TRADINGAGENTS_HOME=/root/.tradingagents/tenants/{tenant_id}` (or the framework's equivalent config knob) so the self-learning is per tenant — one tenant's outcomes must not shape another's PM prompts.
- **Surfacing:** Agent Performance Analytics reads only Postgres (`decisions` ⋈ `decision_outcomes`); the markdown file is never rendered directly. The PM's reflection text is stored in `decision_outcomes.reflection_md` and quoted in the "what the PM learned" panel.
- `decision.final` events carry `reflection_used: true` when the run had prior reflections injected — the UI badges these ("informed by 12 past NVDA decisions").

## 8.4 Market-data abstraction

```python
class MarketDataProvider(Protocol):
    async def quote(self, ticker) -> Quote
    async def candles(self, ticker, range) -> list[Candle]
    async def fundamentals(self, ticker) -> Fundamentals
```

Implementations: `AlphaVantageProvider` (primary, required key), `PolygonProvider`, `FinnhubProvider`, `YFinanceProvider` (keyless fallback). A `FailoverChain` wraps them: per-provider circuit breaker (open after N consecutive failures, half-open probe), rate-limit-aware, all reads through a Redis cache (quotes 15 s TTL, candles 5 min, fundamentals 24 h) so one upstream analysis and N dashboard users share fetches. The framework consumes this via its data-vendor configuration; the same chain serves the product's `/tickers/*` endpoints — one cache, one budget.

## 8.5 Cost control & tracing

- Langfuse callback attached to every graph run: per-agent latency, tokens, cost, tagged `tenant_id`/`analysis_id`/`provider`.
- The runner accumulates usage per node → `usage_ledger` rows on completion; `POST /analyses` pre-checks the tenant's monthly spend vs `monthly_spend_cap_usd` and hard-stops mid-run if a cap is crossed at a node boundary (emit `analysis.failed {error_code: "spend_cap"}`).
- Cost tiers: tenant config pairs a cheap `quick_think_llm` (e.g. Haiku-class) with a strong `deep_think_llm` (e.g. Fable/Opus-class); admin UI shows estimated $/analysis per combination from recent ledger averages.

## 8.6 Upstream hygiene

- Pin `tradingagents` to an exact version in `packages/engine/pyproject.toml`; bumps go through the contract-test suite (node map, structured-output schemas, config keys).
- No monkey-patching. If upstream lacks a hook we need, contribute it upstream (Apache-2.0) or wrap at the boundary.
- Keep the upstream disclaimer framing: all product copy says "research/analysis", never "advice".
