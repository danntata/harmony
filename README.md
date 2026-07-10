# Harmony Capital — white-label AI hedge fund platform

Production-oriented web platform around the [TradingAgents](https://github.com/TauricResearch/TradingAgents) multi-agent framework. Full design package in [docs/](docs/README.md).

## Quickstart (everything runs in Docker)

```bash
cp .env.example .env
docker compose up --build
```

Then open **http://localhost:3000**, enter a ticker, and watch the analysis stream live in the Command Center. By default the engine runs in **stub mode** — a realistic fake pipeline that exercises the entire stack (Postgres, Redis, arq worker, SSE) with no API keys.

To run the real TradingAgents engine:

```bash
# .env: ENGINE_MODE=real, ENGINE_REAL=1, plus ALPHA_VANTAGE_API_KEY and an LLM key
docker compose up --build worker
```

## Layout

| Path | What |
|---|---|
| `apps/web` | Next.js 15 frontend (launcher + live Command Center) |
| `apps/api` | FastAPI gateway: REST + SSE with Postgres-backed replay |
| `apps/worker` | arq worker: runs analyses, persists + publishes events |
| `packages/engine` | the only code that imports `tradingagents` (stub + real runners) |
| `packages/core` | shared SQLAlchemy models + db/redis conventions |
| `infra/docker` | Dockerfiles (compose file at repo root) |
| `docs/` | architecture, schema, API, roadmap — the source of truth |

## How a run flows

`POST /v1/analyses` → row in `analyses` + arq job → worker streams engine events → each event is written to `analysis_events` (replay) and published to Redis (live) → `GET /v1/analyses/{id}/events` serves SSE with `Last-Event-ID` replay → web renders the pipeline.

Research and analysis — not investment advice.
