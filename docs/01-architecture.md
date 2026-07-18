# 1. System Architecture

## 1.1 Diagram

```mermaid
flowchart TB
    subgraph Client["Client (PWA)"]
        WEB["Next.js 15 App Router\nRSC + Server Actions\nTailwind v4 + shadcn/ui"]
        SW["Service Worker\n(offline shell + Web Push receiver)"]
    end

    subgraph Edge["Edge / Auth"]
        CLERK["Clerk / Better Auth\nMFA · Orgs · RBAC"]
        CDN["CDN / Vercel or Caddy"]
    end

    subgraph API["API Layer"]
        GW["FastAPI Gateway\nasync + Pydantic v2\nAuthZ · tenant scoping · rate limits"]
        SSE["SSE Hub\n/analyses/{id}/events"]
    end

    subgraph Workers["Worker Pool (arq)"]
        WRK1["Analysis Worker 1..N\nTradingAgents wrapper"]
        SCHED["Scheduler\ndigests · price alerts · outcome refresh"]
    end

    subgraph Engine["TradingAgents Engine (internal Python service)"]
        TAG["TradingAgentsGraph(config)\n.propagate(ticker, date)"]
        CKPT[("Per-ticker SQLite\nLangGraph checkpoints")]
        DLOG[("~/.tradingagents/memory/\ntrading_memory.md")]
    end

    subgraph Data["Data Stores"]
        PG[("PostgreSQL 16\nSQLAlchemy 2.0 async\nRLS tenant isolation · pgvector")]
        RDS[("Redis\ncache · rate limit · pub/sub · arq queue")]
    end

    subgraph External["External Services"]
        LLM["LLM Providers\nOpenAI · Anthropic · Google · xAI\nDeepSeek · Qwen · GLM · OpenRouter\nAzure · Ollama (local)"]
        MKT["Market Data\nAlpha Vantage (primary)\nPolygon · Finnhub · yfinance (fallback)"]
        STRIPE["Stripe\nsubscriptions + webhooks"]
    end

    subgraph Notify["Notifications"]
        NOVU["Novu / Redis dispatcher"]
        PUSH["Web Push (VAPID)"]
        MAIL["Resend / SMTP\nReact Email templates"]
        HOOKS["Telegram / Discord webhooks"]
    end

    subgraph Obs["Observability"]
        LF["Langfuse\nLLM traces · cost per run"]
        PH["PostHog\nproduct analytics · flags · replay"]
        SENTRY["Sentry + OTel + JSON logs"]
    end

    WEB --> CDN --> GW
    WEB <--> CLERK
    GW <--> CLERK
    WEB -->|"EventSource"| SSE
    GW -->|"enqueue job"| RDS
    RDS -->|"dequeue"| WRK1
    WRK1 --> TAG
    TAG <--> CKPT
    TAG <--> DLOG
    TAG <--> LLM
    TAG <--> MKT
    WRK1 -->|"node events"| RDS
    RDS -->|"pub/sub"| SSE
    WRK1 --> PG
    GW <--> PG
    GW <--> RDS
    WRK1 --> NOVU
    NOVU --> PUSH & MAIL & HOOKS
    PUSH --> SW
    GW <--> STRIPE
    TAG -.traces.-> LF
    WEB -.events.-> PH
    GW & WRK1 -.errors/traces.-> SENTRY
```

## 1.2 Narrative

**Three runtime tiers, one contract.** The system is a thin web tier (Next.js), a thin API tier (FastAPI), and a worker tier that owns all TradingAgents execution. The framework is never imported by the web layer — it lives behind the **Engine wrapper** (see [doc 08](08-tradingagents-integration.md)), an internal Python package the workers call. This keeps upstream upgrades (it's Apache-2.0, actively developed) a one-package bump.

**Life of an analysis request:**

1. User clicks "Analyze NVDA". A Server Action calls `POST /v1/analyses`. FastAPI validates the session (Clerk JWT), checks the tenant's tier quota and LLM spend cap, inserts an `analyses` row (`status=queued`), and enqueues an arq job keyed by `analysis_id`. Response returns in <100 ms with the id.
2. The frontend immediately opens `GET /v1/analyses/{id}/events` (SSE). The Command Center renders the pipeline in "queued" state.
3. A worker dequeues the job, resolves the tenant's LLM config (provider, `deep_think_llm`, `quick_think_llm`, `max_debate_rounds`), builds `TradingAgentsGraph(config)` with `checkpoint_enabled: true`, and streams LangGraph node events. Every node transition and reasoning delta is published to Redis channel `analysis:{id}` **and** appended to `analysis_events` (so late joiners and page reloads replay history via `Last-Event-ID`).
4. Any API replica subscribed to that Redis channel forwards events to connected SSE clients — no sticky sessions needed.
5. If the worker dies mid-run, arq retries the job; LangGraph resumes from the per-ticker SQLite checkpoint. The UI sees a `checkpoint.resumed` event, not a restart.
6. On completion the worker parses the structured outputs (Research Manager, Trader, Portfolio Manager) into typed rows (`agent_outputs`, `decisions`), records token/cost usage against the tenant's ledger (mirrored in Langfuse), and fires the "analysis complete" notification through the dispatcher.
7. A nightly scheduler job re-reads the decision log, fetches realized returns (raw + alpha vs SPY) for matured decisions, and writes `decision_outcomes` — the data behind Agent Performance Analytics.

**Tenancy.** One database, `tenant_id` on every row, enforced by Postgres RLS with `SET app.tenant_id` per request/job (see [doc 02](02-database-schema.md)). Branding, theme tokens, LLM config, data-provider keys, and notification templates are all tenant rows resolved at request time — the white-label mechanism is data, not deployment.

**Why these choices hold up:**
- **SSE over WebSockets** — agent progress is strictly server→client; SSE gives auto-reconnect + `Last-Event-ID` replay for free and traverses proxies trivially. WS is reserved for future bidirectional needs (collaborative annotations).
- **arq over Celery** — jobs are few, long, and idempotent-resumable (checkpoints do the heavy lifting); a lightweight Redis-backed queue is enough and one less broker to run.
- **Redis is the only coordination point** — queue, pub/sub, cache, rate limiting. Dragonfly is a drop-in if throughput demands it.
- **Postgres is the source of truth** — the engine's file artifacts (decision log, checkpoints) are treated as engine-internal; everything the product shows is parsed into Postgres first.

## 1.3 Deployment topologies

| Mode | Web | API + Workers | Postgres | Redis |
|---|---|---|---|---|
| Self-host (single VPS) | Docker `web` behind Caddy | Docker `api` + `worker` (scale via Coolify/Dokploy) | Docker `postgres` | Docker `redis` |
| Cloud | Vercel | Fly.io / Railway (API + worker apps) | Neon / Supabase | Upstash |

Both come from the same images; see [doc 07](07-docker.md). CI/CD via GitHub Actions: lint → test → build images → deploy with health-check gated rollout (zero downtime: API replicas drain SSE connections on SIGTERM; clients auto-reconnect and replay).

## 1.4 Post-addendum surfaces (FX-A → FIN-B, shipped 2026-07)

Everything below is tenant-branded through the same runtime-theme mechanism
(CSS vars from `/v1/public/theme`) — no per-tenant builds, ever.

- **Multi-asset engine (FX-A/FX-B):** instrument classification (fx / metal /
  crypto / equity / index / OCC option, `+` CFD marker), per-class analyst
  graphs and benchmarks, 5dp/3dp FX precision end-to-end, timeframes
  (15m/1h/4h/1d) with candle-close anchoring, a 24/5 FX calendar, and the
  candle-close scheduler with per-tenant cadence cost confirmation.
- **Validation sidecar (VT-A):** `vibetrading` container (pinned, internal
  network only) gives every executable signal a second opinion — backtest,
  Monte Carlo, walk-forward — persisted in `signal_validations` with a
  versioned composite conviction; product surface at `/validation/{id}`;
  geometry-keyed cache; per-tenant daily quotas; failure semantics
  guarantee the sidecar can die without touching a signal.
- **Demo execution (VT-B/VT-C):** paper-only broker adapters (structural
  practice-host pinning, live configs rejected at the adapter — test-gated),
  fail-closed mandates, two-tap execute flow, kill switch, Demo Portfolio,
  track-record-gated scheduled paper execution, unified notification
  lifecycle with quiet-hour-exempt fills. **No live-money path exists.**
- **Alpha Zoo + Shadow Account (VT-D):** 460-factor library benched against
  fixed universes with an FX applicability guard; journal upload (consent,
  owner-private, GDPR-cascading) → four behavioral diagnostics + the
  Harmony adherence comparison; tenant-branded PDF exports.
- **Operator deck (FIN-A/FIN-B):** FinceptTerminal (pinned AppImage)
  streamed over KasmVNC through an admin-only authenticated proxy at the
  Terminal tab; `apps/operator-api` exposes MCP read/judgment tools
  (trigger, explain, provenance, status, notes) — the tool surface contains
  no order-placing capability, asserted by a release-gate test.
