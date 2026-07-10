# 12. Scalability & Security Notes

## 12.1 Scalability

**Workers are the unit of scale.** One analysis ≈ one long job (minutes, LLM-bound). Concurrency = worker replicas × `max_jobs`. Autoscale signal: arq queue depth + median wait (both in Redis, exported via OTel). Fly.io/K8s scale rule: queue_wait_p50 > 60 s → +1 worker.

**Queue backpressure.** Per-tenant token bucket at enqueue (tier-based analyses/day + burst); queue depth cap returns 429 with Retry-After rather than unbounded growth; Institutional tier gets a priority queue (separate arq queue polled first). Spend caps stop runaway cost before infra feels it.

**SSE at scale.** Any API replica serves any stream (Redis pub/sub + Postgres replay), so SSE connections load-balance freely; each connection is one cheap asyncio task. 10k concurrent viewers ≈ a few API replicas. Heartbeats keep proxies from reaping idle streams.

**Market-data caching.** All reads through the Redis-cached `FailoverChain` (quotes 15 s, candles 5 min, fundamentals 24 h): N users watching NVDA = 1 upstream call. Per-provider circuit breakers + rate-limit budgeting keep Alpha Vantage's free-tier limits survivable; failover order per data type is tenant-configurable.

**Per-provider LLM failover.** Provider outage → circuit breaker opens → optional tenant-configured fallback provider for `quick_think_llm` (deep-think falls back only with explicit opt-in, since model quality shapes verdicts); otherwise fail fast with a clear `analysis.failed` and no charge.

**Postgres.** `analysis_events` is the growth table → monthly partitions, 90-day retention (full transcripts remain reconstructable from `agent_outputs`); `usage_ledger` partitioned likewise. Read replicas only if admin analytics ever contends with OLTP — PostHog/Langfuse absorb most analytical load by design.

**Checkpoint/decision-log state.** Single-VPS: one shared Docker volume. Multi-node: small shared filesystem (EFS/NFS) — files are tiny (SQLite + markdown). Long-term option: upstream a Postgres checkpointer contribution.

## 12.2 Security & compliance checklist

- **AuthZ:** every endpoint behind the middleware chain (doc 03 §3.2); RLS as the second, database-enforced layer — a missing `where tenant_id` can't leak cross-tenant.
- **Secrets:** platform secrets in env/vault only; tenant provider keys AES-GCM encrypted at rest (`SECRET_ENCRYPTION_KEY` from vault), write-only API (last4 readback), rotation logged to `audit_log`.
- **Rate/spend limits:** per-user and per-tenant sliding windows (Redis); LLM spend caps enforced pre-enqueue and at node boundaries.
- **Audit:** all admin mutations (branding, keys, roles, templates) → `audit_log` with actor, target, IP.
- **GDPR:** self-serve export (JSON of all user-linked rows) + delete (cascade + Stripe customer deletion + PostHog `$delete_person`); session replay masks financial values.
- **Compliance posture:** research tool, not investment advice — persistent disclaimer component, template-enforced email footer, no order execution in v1 (broker connections read-only in v1.2). Terms reviewed before launch in any jurisdiction with financial-promotion rules (UK FCA s21, EU MiCA-adjacent framing).
- **Supply chain:** pinned deps, lockfiles, Dependabot, image scanning in CI; upstream `tradingagents` bumps go through the contract-test gate.
