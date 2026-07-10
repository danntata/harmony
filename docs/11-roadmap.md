# 11. Phased Roadmap

## Phase 0 — Foundations (wk 1–2)
Monorepo scaffold, CI, compose stack boots end-to-end; Clerk auth + tenants + RLS migrations; `packages/engine` proves one full `TradingAgentsGraph` run streaming typed events to a bare SSE page (walking skeleton — de-risks the whole product).

## MVP (wk 3–8) — "run an analysis, watch it think, get told when it's done"
- **Auth & tenancy:** sign-up, orgs, RBAC, tenant theming (CSS vars pipeline), default Harmony Capital brand.
- **Command Center** with live SSE streaming, pipeline visualization, debate view, verdict card, checkpoint-resume UX.
- **Research Terminal:** per-ticker memos from structured outputs, quote + candles, run-analysis CTA. (PDF export if time allows, else v1.1.)
- **Watchlist** + quote cache + failover chain (Alpha Vantage primary, yfinance fallback).
- **Notifications:** analysis-complete via Web Push + email + in-app bell; preference matrix; quiet hours.
- **Basic dashboard:** watchlist, recent decisions, AI conviction, active analyses (portfolio tiles stubbed).
- **Billing:** Stripe, 4 tiers, server-side gates (analyses/day is the primary meter).
- **Ops:** Langfuse tracing, Sentry, usage ledger + spend caps, admin panel v1 (branding, LLM config, users, usage).
- **Exit criteria:** stranger completes signup → first analysis → notification → memo view unaided; worker kill mid-run resumes visibly; two tenants show different brands from one deployment.

## v1.1 (wk 9–14) — "acting on the research"
- **Trade Ideas Center** (decisions → ideas with entry/stop/target/sizing) + signal alerts + price/risk alerts (scheduler).
- **Portfolio Intelligence:** manual entry + CSV import, exposure/concentration/diversification, AI recs vs holdings.
- **Digests** (daily/weekly branded email brief) + PDF export + notification template editor.
- **PostHog funnels/retention** wired end-to-end, session replay with masking, first pricing A/B.
- **Agent Performance Analytics v1:** decision outcomes table, per-agent accuracy, alpha vs SPY (nightly refresh job matured by now).

## v1.2 (wk 15–22) — "professional depth"
- **Strategy Lab:** backtests as worker jobs, strategy compare, parameter sweeps, saved strategies (Professional+).
- **Broker connections:** Plaid/SnapTrade read-only import (still no order execution — compliance line holds).
- **Institutional tier:** multi-seat teams, API access, custom LLM endpoints (incl. dedicated Ollama), priority queue lane, SLA dashboards.
- **Hardening:** pgvector similarity search over past research, Novu migration if notification volume warrants, multi-node worker story (shared checkpoint volume → NFS/EFS).

**Cross-phase invariants:** disclaimers on every surface from day one; no framework forking; every feature gated server-side; audit log grows with each admin capability.
