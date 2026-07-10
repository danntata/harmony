# 9. Analytics Event Taxonomy & Observability Plan

## 9.1 PostHog — product analytics

Autocapture on, plus typed custom events (single source: `packages/api-client/analytics.ts`, mirrored server-side):

| Event | Key properties | Fired from |
|---|---|---|
| `signup_completed` | `method`, `tenant` | web |
| `onboarding_completed` | `watchlist_size` | web |
| `analysis_requested` | `ticker`, `tier`, `source` (dashboard/terminal/hub) | server |
| `analysis_completed` | `ticker`, `duration_ms`, `rating`, `cost_usd` | worker |
| `analysis_failed` | `error_code` | worker |
| `report_viewed` | `ticker`, `tab`, `age_hours` | web |
| `report_exported` | `format: pdf` | server |
| `signal_acted_on` | `direction`, `confidence`, `ticker` | web |
| `watchlist_added` / `watchlist_removed` | `ticker`, `list_size` | server |
| `portfolio_imported` | `method: manual|csv`, `rows` | server |
| `notification_clicked` | `notif_type`, `channel` | web/SW |
| `notification_prefs_changed` | `notif_type`, `channel`, `enabled` | server |
| `tier_upgraded` / `tier_downgraded` | `from`, `to`, `mrr_delta` | Stripe webhook |
| `digest_opened` | `cadence` | email pixel |

Naming: `object_verb` past tense, snake_case; every event carries `tenant_id`, `tier`, `session_id` as super-properties. Server-side events go through PostHog's Python client from API/worker so ad-blockers don't hole the funnel.

**Funnels:** `signup_completed → analysis_requested → analysis_completed → report_viewed → tier_upgraded` (activation) and `notification_clicked → report_viewed` (re-engagement). **Retention:** weekly cohorts on `analysis_requested`. **Flags:** gradual rollout of modules (`strategy-lab`, `digest-v2`) and pricing-page A/B. **Session replay:** on, with masking rules for portfolio values and holdings (CSS-class based `ph-no-capture`).

## 9.2 Langfuse — LLM observability

- Callback handler on every `TradingAgentsGraph` run; trace = analysis, spans = agents/nodes.
- Tags: `tenant_id`, `analysis_id`, `provider`, `deep_model`, `quick_model`, `debate_rounds`.
- Dashboards: cost per analysis (p50/p95), cost per tenant per month, token split quick-vs-deep, per-agent latency, provider error rates.
- Budget alerts: scheduled job compares month-to-date ledger vs `monthly_spend_cap_usd`; 80% → admin notification, 100% → new analyses blocked (402).
- Admin panel embeds ledger-derived charts and deep-links to the Langfuse trace for any analysis (debugging a weird verdict = one click).

## 9.3 Platform observability

- **Sentry**: Next.js + FastAPI + worker SDKs, release tagging from git SHA, SSE disconnect storms alerted.
- **OpenTelemetry**: FastAPI auto-instrumentation + manual spans around queue enqueue→dequeue (queue latency is the #1 UX metric) and provider calls; exported to the collector (self-host) or vendor.
- **Structured JSON logs**: one line per request/job with `tenant_id`, `analysis_id`, `trace_id` correlation.
- **Health**: `/healthz` (liveness), `/readyz` (DB+Redis ping); worker heartbeat key in Redis surfaced in admin health page.

## 9.4 Operator business dashboard (admin panel)

MRR + movement (Stripe), DAU/WAU, analyses/day, median queue wait, cost per analysis vs revenue per user (unit economics tile), agent accuracy over time (from `decision_outcomes` — is the reflection loop actually improving hit rate?), notification CTR by type/channel.
