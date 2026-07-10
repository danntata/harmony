# 7. Docker Architecture

Extends the upstream TradingAgents Dockerfile/compose — the `worker` image builds `FROM` (or replicates) the upstream Python 3.13 base so framework deps stay aligned, then adds `harmony_engine` + `harmony_worker`.

## compose.yaml (self-host baseline)

```yaml
services:
  proxy:
    image: caddy:2                     # TLS, per-tenant custom domains
    ports: ["80:80", "443:443"]
    volumes: [./Caddyfile:/etc/caddy/Caddyfile, caddy_data:/data]

  web:
    build: {context: ., dockerfile: infra/docker/web.Dockerfile}
    environment:
      NEXT_PUBLIC_API_URL: https://api.${DOMAIN}
      NEXT_PUBLIC_BRAND_NAME: ${BRAND_NAME:-Harmony Capital}   # fallback only
    depends_on: [api]

  api:
    build: {context: ., dockerfile: infra/docker/api.Dockerfile}
    environment: &backend_env
      DATABASE_URL: postgresql+asyncpg://harmony:${PG_PASSWORD}@postgres/harmony
      REDIS_URL: redis://redis:6379
      SECRET_ENCRYPTION_KEY: ${SECRET_ENCRYPTION_KEY}   # provider-key AES-GCM
      CLERK_SECRET_KEY: ${CLERK_SECRET_KEY}
      LANGFUSE_HOST: ${LANGFUSE_HOST:-}
      SENTRY_DSN: ${SENTRY_DSN:-}
    healthcheck: {test: ["CMD", "curl", "-f", "http://localhost:8000/healthz"], interval: 10s}
    depends_on: {postgres: {condition: service_healthy}, redis: {condition: service_started}}
    deploy: {replicas: 2}              # SSE clients reconnect on rollout

  worker:
    build: {context: ., dockerfile: infra/docker/worker.Dockerfile}
    environment: *backend_env
    volumes:
      - engine_state:/root/.tradingagents   # decision log + checkpoints survive restarts
    deploy: {replicas: 2}              # scale = concurrent analyses
    stop_grace_period: 30s             # finish current node; checkpoint covers the rest

  scheduler:                           # arq cron: digests, outcome refresh, price alerts
    build: {context: ., dockerfile: infra/docker/worker.Dockerfile}
    command: ["python", "-m", "harmony_worker.scheduler"]
    environment: *backend_env

  postgres:
    image: pgvector/pgvector:pg16
    environment: {POSTGRES_DB: harmony, POSTGRES_USER: harmony, POSTGRES_PASSWORD: ${PG_PASSWORD}}
    volumes: [pg_data:/var/lib/postgresql/data]
    healthcheck: {test: ["CMD-SHELL", "pg_isready -U harmony"], interval: 5s}

  redis:
    image: redis:7-alpine
    command: ["redis-server", "--appendonly", "yes"]   # arq jobs survive restart
    volumes: [redis_data:/data]

volumes: {pg_data: {}, redis_data: {}, caddy_data: {}, engine_state: {}}
```

## compose.ollama.yaml (local-LLM profile, mirrors upstream's)

```yaml
services:
  ollama:
    image: ollama/ollama:latest
    profiles: [ollama]
    volumes: [ollama_models:/root/.ollama]
    # gpu: uncomment deploy.resources.reservations.devices for NVIDIA
  worker:
    environment: {OLLAMA_BASE_URL: http://ollama:11434}
volumes: {ollama_models: {}}
```

## compose.observability.yaml (optional self-hosted stack)

`langfuse` (+ its clickhouse/postgres), `posthog` (or point at PostHog Cloud), `otel-collector`. Kept in a separate file so a minimal VPS install can skip it and use cloud endpoints.

## Operational notes

- **Zero-downtime:** API replicas behind Caddy; SIGTERM → stop accepting, drain SSE (clients auto-reconnect with `Last-Event-ID`). Workers: `stop_grace_period` + LangGraph checkpoint = no lost analyses.
- **engine_state volume:** per-ticker checkpoint SQLite and `trading_memory.md` are engine-internal but must persist; the nightly `decision_log` parser is the bridge into Postgres. With multiple workers, each keeps its own checkpoint volume — jobs are pinned per-analysis so resume lands on any worker via the shared volume (single-VPS) or a small NFS/EFS mount (multi-node).
- **Coolify/Dokploy:** point at the repo, it reads compose; secrets via their UI → env.
- **Cloud path:** same images — Fly.io apps for `api`/`worker`/`scheduler`, Vercel replaces `web`+`proxy`, Neon replaces `postgres`, Upstash replaces `redis`.
