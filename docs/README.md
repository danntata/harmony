# Harmony Capital — Design Package

White-label AI hedge fund platform built around the [TradingAgents](https://github.com/TauricResearch/TradingAgents) framework (Apache-2.0). This directory is the complete design deliverable set from the project brief.

| Doc | Covers (brief deliverable #) |
|---|---|
| [01 · System Architecture](01-architecture.md) | Diagram + narrative (1) |
| [02 · Database Schema](02-database-schema.md) | Multi-tenant schema + RLS (2) |
| [03 · API Design](03-api-design.md) | REST + SSE event contracts (3) |
| [04 · Frontend](04-frontend.md) | Route map + component hierarchy + theming contract (4) |
| [05 · User Journeys](05-user-journeys.md) | Journeys + wireframes for the 8 modules (5) |
| [06 · Monorepo](06-monorepo.md) | Turborepo layout (6) |
| [07 · Docker](07-docker.md) | Compose architecture incl. Ollama profile (7) |
| [08 · TradingAgents Integration](08-tradingagents-integration.md) | Wrapper, event bridge, checkpoints, decision log (8) |
| [09 · Analytics & Observability](09-analytics-observability.md) | Event taxonomy, Langfuse, Sentry/OTel (9) |
| [10 · Notifications](10-notifications.md) | Channels, preferences, templates (10) |
| [11 · Roadmap](11-roadmap.md) | MVP → v1.1 → v1.2 (11) |
| [12 · Scalability & Security](12-scalability-security.md) | Scale notes + security checklist (13, plus brief §9) |
| UI Mockups | Frost-glass mockups (12) — published as an interactive artifact; source in `mockups/` |

**Core invariants** (repeated across docs because they're load-bearing):
1. TradingAgents is wrapped in `packages/engine`, never forked; the LangGraph node→event map is the only topology coupling.
2. Tenancy is data: branding, theme tokens, LLM config, keys, templates are tenant rows; RLS enforces isolation at the database.
3. SSE with Postgres-backed replay (`Last-Event-ID`) makes streams reload-safe and replica-agnostic.
4. Everything user-facing is "research/analysis", never "advice" — enforced in components and email templates, not just copy review.
