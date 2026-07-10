# 6. Monorepo Structure (Turborepo)

```
harmony/
├─ turbo.json                     # pipeline: lint → typecheck → test → build
├─ pnpm-workspace.yaml
├─ .github/workflows/             # ci.yml, deploy.yml (health-gated)
├─ apps/
│  ├─ web/                        # Next.js 15 (routes per doc 04)
│  │  ├─ app/
│  │  ├─ lib/                     # api client glue, useAnalysisStream, posthog
│  │  └─ public/  next.config.ts  serwist.config.ts
│  ├─ api/                        # FastAPI gateway (uv-managed Python)
│  │  ├─ src/harmony_api/
│  │  │  ├─ main.py  deps.py      # auth, tenant GUC, rate limit deps
│  │  │  ├─ routers/              # analyses, tickers, watchlists, ideas,
│  │  │  │                        # portfolios, market, agents, notifications,
│  │  │  │                        # billing, admin
│  │  │  ├─ sse.py                # replay + Redis pub/sub bridge
│  │  │  └─ services/             # quota, spend-cap, feature gates
│  │  └─ pyproject.toml
│  └─ worker/                     # arq workers + scheduler
│     ├─ src/harmony_worker/
│     │  ├─ jobs/                 # run_analysis, refresh_outcomes, send_digest,
│     │  │                        # price_alerts, backtest (v1.2)
│     │  └─ main.py               # WorkerSettings, tenant GUC hook
│     └─ pyproject.toml
├─ packages/
│  ├─ ui/                         # shared React components (doc 04 §4.3)
│  ├─ config/                     # theme tokens, eslint, tsconfig, tailwind preset
│  ├─ api-client/                 # openapi-typescript generated client + zod
│  ├─ emails/                     # React Email templates (per-tenant themed)
│  └─ engine/                     # ★ Python: TradingAgents wrapper (doc 08)
│     ├─ src/harmony_engine/
│     │  ├─ runner.py             # AnalysisRunner: graph build, event bridge
│     │  ├─ events.py             # typed event models (SSE taxonomy)
│     │  ├─ outputs.py            # PMDecision / TradeProposal / ResearchVerdict
│     │  ├─ providers.py          # tenant LLM config → framework config
│     │  ├─ marketdata.py         # provider abstraction + failover
│     │  └─ decision_log.py       # trading_memory.md parser → DB rows
│     └─ pyproject.toml           # depends on tradingagents (pinned)
├─ infra/
│  ├─ docker/                     # Dockerfiles: web, api, worker (worker extends upstream image)
│  ├─ compose.yaml  compose.ollama.yaml  compose.observability.yaml
│  └─ migrations/                 # alembic (shared by api + worker)
└─ docs/                          # this design package
```

Notes:
- Python apps/packages use **uv workspaces**; Turborepo orchestrates them alongside pnpm via `package.json` script shims (`"build": "uv sync && uv run pytest"`), so `turbo run test` covers both worlds.
- `packages/engine` is the only place that imports `tradingagents`. API and worker depend on it; web depends only on `api-client`.
- One alembic migration tree shared by api/worker, owned by `infra/migrations`.
