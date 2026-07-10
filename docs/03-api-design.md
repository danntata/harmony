# 3. API Design (REST + SSE)

Base: `https://api.{tenant-domain}/v1`. Auth: `Authorization: Bearer <Clerk JWT>`; tenant resolved from JWT org claim or `X-Tenant` (custom domains map to tenant slug at the edge). All list endpoints: cursor pagination (`?cursor=&limit=`). Errors: RFC 9457 problem+json.

## 3.1 Resource map

| Method & path | Purpose | Notes |
|---|---|---|
| `POST /analyses` | Start an analysis | body `{ticker, trade_date?}`; 402 if quota/spend cap hit; returns `{id, status}` |
| `GET /analyses` | List runs | filters: `ticker`, `status`, `user_id` |
| `GET /analyses/{id}` | Full result | includes typed `agent_outputs`, `decision` |
| `GET /analyses/{id}/events` | **SSE stream** | see §3.3 |
| `POST /analyses/{id}/cancel` | Cancel a run | worker aborts at next node boundary |
| `GET /analyses/{id}/report.pdf` | Export memo PDF | tier-gated |
| `GET /tickers/{sym}/research` | Latest research per ticker | Research Terminal data |
| `GET /tickers/{sym}/quote` `/candles` | Market data (cached) | Redis TTL cache, provider failover |
| `GET/POST /watchlists`, `PUT/DELETE /watchlists/{id}`, `PUT /watchlists/{id}/items/{ticker}` | Watchlist CRUD | |
| `GET /ideas` | Trade ideas feed | filters: direction, status, ticker |
| `GET/POST /portfolios`, `POST /portfolios/{id}/import` (CSV), `CRUD /portfolios/{id}/holdings` | Portfolio Intelligence | |
| `GET /portfolios/{id}/insights` | Exposure/concentration/AI recs | computed, cached |
| `GET /market/overview` `/sectors` `/calendar` `/movers` | Market Intelligence Hub | cached aggregates |
| `GET /agents/performance` | Per-agent accuracy, alpha per decision | from `decision_outcomes` |
| `GET /notifications`, `POST /notifications/read`, `GET/PUT /notification-preferences` | In-app feed + prefs | |
| `POST /push/subscriptions`, `DELETE /push/subscriptions/{id}` | Web Push registration | |
| `GET /me`, `GET /me/entitlements` | Session + resolved feature gates | frontend gate source |
| `POST /billing/checkout`, `POST /billing/portal`, `POST /webhooks/stripe` | Stripe | webhook verifies signature |

**Admin (`/admin`, role ≥ admin, super_admin for cross-tenant):**
`GET/PUT /admin/branding` · `GET/PUT /admin/llm-config` · `CRUD /admin/provider-keys` (write-only values, last4 readback) · `GET /admin/users`, `PUT /admin/users/{id}/role` · `GET /admin/usage` (cost per analysis/user/tier, from `usage_ledger` + Langfuse link-outs) · `GET /admin/health` · `CRUD /admin/notification-templates` · `GET /admin/audit-log`.

## 3.2 Enforcement middleware (order matters)

1. AuthN (JWT verify) → 2. tenant resolution + `SET app.tenant_id` → 3. RBAC check → 4. tier feature gate (`tier_features`) → 5. rate limit (Redis sliding window, per user + per tenant) → 6. spend-cap check on `POST /analyses` (sum `usage_ledger` this month vs `monthly_spend_cap_usd`).

## 3.3 SSE contract — `GET /analyses/{id}/events`

- `Content-Type: text/event-stream`; heartbeat comment every 15 s.
- Every event has monotonic `id:` = `seq` from `analysis_events`. Reconnecting clients send `Last-Event-ID`; the server replays missed rows from Postgres, then re-attaches to the live Redis channel. Late joiners get the full history the same way.
- Stream ends with `analysis.completed` | `analysis.failed` | `analysis.canceled`, then close.

```
id: 17
event: agent.reasoning
data: {"agent":"bull","delta":"Margins expanded for the 6th straight quarter..."}
```

## 3.4 Event taxonomy (maps 1:1 to LangGraph nodes)

| `event` | `data` payload | Fired when |
|---|---|---|
| `analysis.queued` | `{position}` | job enqueued |
| `analysis.started` | `{config: {provider, deep_think_llm, quick_think_llm, max_debate_rounds}}` | worker picks up |
| `checkpoint.resumed` | `{from_node}` | LangGraph resumed after worker restart |
| `agent.started` | `{agent, team}` | node entered (teams: analyst, researcher, trader, risk, pm) |
| `agent.reasoning` | `{agent, delta}` | streaming token/summary delta |
| `agent.completed` | `{agent, summary, structured?, tokens, cost_usd, latency_ms}` | node exited |
| `debate.round` | `{round, of, bull_summary, bear_summary}` | each researcher debate round |
| `debate.verdict` | `{research_manager: <structured>}` | Research Manager structured output |
| `trade.proposal` | `{trader: <structured>}` | Trader structured output (timing + magnitude) |
| `risk.assessment` | `{volatility, liquidity, exposure, verdict}` | Risk team node |
| `decision.final` | `{rating: 1-5, action, confidence, thesis_summary, risks, horizon, reflection_used: bool}` | Portfolio Manager structured output |
| `analysis.completed` | `{analysis_id, decision_id, duration_ms, total_cost_usd}` | terminal |
| `analysis.failed` | `{error_code, message, retryable}` | terminal |
| `analysis.canceled` | `{}` | terminal |

Frontend rule: the Command Center pipeline visualization is driven purely by `agent.started`/`agent.completed` (state machine), the transcript panes by `agent.reasoning` and `debate.round` — no payload parsing of free text.

## 3.5 Structured output models (Pydantic, shared shape with TS via OpenAPI)

```python
class PMDecision(BaseModel):          # Portfolio Manager (v0.2.4 structured output)
    rating: Annotated[int, Field(ge=1, le=5)]
    action: Literal["strong_sell","sell","hold","buy","strong_buy"]
    confidence: float
    thesis_summary: str
    key_risks: list[str]
    horizon: str

class TradeProposal(BaseModel):       # Trader
    direction: Literal["buy","sell","hold"]
    timing: str
    magnitude_pct: float
    entry_zone: tuple[float, float] | None
    stop_loss: float | None
    take_profit: float | None

class ResearchVerdict(BaseModel):     # Research Manager
    stance: Literal["bullish","bearish","neutral"]
    conviction: float
    bull_points: list[str]
    bear_points: list[str]
```

OpenAPI schema is generated by FastAPI and consumed by `packages/api-client` (openapi-typescript) so web types never drift.
