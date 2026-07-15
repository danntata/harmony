# Harmony Capital — Build Task List

This file is the single source of truth for building the app to completion. It is written to be executed by Claude, phase by phase, session by session.

## How to work this file (read every session)

1. Find the first unchecked task in the lowest incomplete phase. Phases are ordered by dependency — do not skip ahead unless a task is explicitly marked `[parallel-ok]`.
2. Before coding, re-read the phase's **Context** block and the referenced docs/files.
3. A task is done only when its **DoD** (definition of done) passes. Run the check yourself.
4. After each task: check the box here, run the full test suite (`make test` or per-package), and commit with message `phase-N: <task summary>`.
5. Never break the walking skeleton: `docker compose up --build` + stub analysis stream must work at the end of every session. If it doesn't, fixing it is the next task regardless of what this file says.
6. If a task turns out to need splitting, split it in this file first, then execute.
7. Conventions: engine imports of TradingAgents live ONLY in `packages/engine`; worker persists events before publishing; API replays from Postgres on `Last-Event-ID`; all theme values come from tenant config tokens, never hardcoded; server-side authorization on every endpoint.

Status legend: `[ ]` todo · `[x]` done · `[~]` in progress (only one `[~]` allowed at a time) · `[!]` blocked on external input (code done where possible; unblock note inline).

---

## Phase 0 — Walking skeleton ✅ COMPLETE

- [x] Monorepo scaffold (engine, core, api, worker, web, infra, CI)
- [x] Compose stack: postgres(pgvector), redis, api, worker, web
- [x] Stub engine streaming full event taxonomy over SSE with Postgres replay
- [x] Command Center page rendering live stream in frost-glass tokens
- [x] Initial git commit (split from commit+push per rule 6)
- [x] Push to remote — https://github.com/danntata/harmony.git. *(pushed 2026-07-11 after gh auth; merged GitHub's auto-init commit keeping project README)*

---

## Phase 1 — Real engine bridge

**Context:** `StubRunner` proves the pipeline; `real.py` currently calls `propagate()` and emits coarse per-team events. Goal: node-level fidelity from the real framework. Needs an LLM key + `ALPHA_VANTAGE_API_KEY` in `.env` to verify — ask the user for keys before starting.

- [!] Bridge LangGraph `astream_events` → our event taxonomy in `packages/engine/real.py`: map each graph node (4 analysts, bull/bear debate rounds, trader, risk, portfolio_manager) to `agent.started` / `agent.delta` / `agent.completed` events with reasoning deltas. **DoD:** a real NVDA run in the Command Center shows per-agent streaming indistinguishable in shape from stub mode. *(BLOCKED: Anthropic account has no API credits — bridge implemented, contract tests pass, wiring verified end-to-end incl. clean analysis.failed on the billing error, 2026-07-11. Unblock: add credits at console.anthropic.com, run one NVDA analysis, confirm per-agent streaming.)*
- [ ] Parse structured outputs (Research Manager, Trader, Portfolio Manager) into the typed `PMDecision`/`TradeProposal` models; five-tier rating preserved. **DoD:** `decision.final` payload validates against Pydantic models on a real run.
- [ ] Enable and wire checkpoint resume: `checkpoint_enabled` in engine config; on worker crash/restart mid-run, the job resumes from last node and the SSE stream continues (emit `analysis.resumed`). **DoD:** kill the worker mid-analysis, restart, run completes without restarting from node 1.
- [ ] Real token/cost accounting: capture per-agent token usage from provider callbacks into `analysis_costs` table (agent, model, prompt_tokens, completion_tokens, usd). **DoD:** `analysis.completed` event carries real cost; row totals match provider usage.
- [ ] Decision-log ingestion: after each run, parse the framework's memory log entry (decision, later realized return + reflection) into a `decisions` table keyed by ticker/date. **DoD:** two sequential runs on the same ticker produce a decision row and, on the second, a reflection row.
- [ ] Provider abstraction pass-through: expose `llm_provider`, `deep_think_llm`, `quick_think_llm`, `max_debate_rounds` as per-request config (validated allowlist), default from env. **DoD:** two runs with different providers both succeed (or cleanly error with `analysis.failed` + reason).
- [ ] Failure taxonomy: rate-limit, provider-down, data-provider-missing → typed `analysis.failed` events with user-safe messages; retry policy in arq (max 2, exponential). **DoD:** revoke the Alpha Vantage key, run analysis, UI shows a clean failure card, job does not retry forever.

---

## Phase 2 — Auth, tenants, and runtime theming

**Context:** everything is anonymous and single-brand. This phase creates the identity + tenancy backbone the rest gates on.

- [x] Auth: self-hosted email/password in the API (argon2 hashing, HS256 JWT) with register/login/me endpoints and web sign-in/up pages; SSE auth via `access_token` query param (EventSource can't set headers). *(Amended from "Clerk integration" per rule 6: Clerk would add a second external-account blocker; the brief approves self-hostable auth. Clerk/Better Auth swap path documented in docs/03; MFA moved to Phase 12 hardening.)* **DoD:** unauthenticated `POST /v1/analyses` → 401; signed-in user succeeds.
- [x] Tenant schema: `tenants`, `memberships` (user_id, tenant_id, role: viewer|member|admin|super_admin), `tenant_settings` (brand name, logo URLs, theme tokens JSON, fonts, domain). Alembic migration. *(alembic replaces create_all; api entrypoint runs upgrade head)*
- [x] Tenant scoping on all queries (tenant_id column + repository-layer enforcement; add Postgres RLS policies). **DoD:** integration test proves tenant A cannot read tenant B's analyses via any endpoint. *(forced RLS + non-superuser harmony_app role — superusers bypass RLS, caught by the isolation test; test_tenant_isolation.py passes)*
- [x] Runtime theming: web fetches tenant theme at request time (RSC), injects CSS variables; remove the `NEXT_PUBLIC_BRAND_NAME` build-arg hack. **DoD:** change brand name + primary color in DB, hard refresh, no rebuild, UI reflects it. *(verified: DB update → title/tokens change live, reverted cleanly)*
- [x] Per-user rate limits (Redis) on analysis creation; per-tenant concurrent-analysis cap. **DoD:** exceeding the cap returns 429 with retry-after. *(verified: 4th concurrent → 429, Retry-After: 60)*
- [x] Seed script: demo tenant + admin user for local dev. *(make seed → admin@harmonycapital.dev; idempotent)*

---

## Phase 3 — Research Terminal + watchlist (first real product surface)

**Context:** turn structured agent outputs into the institutional memo experience. MVP module #1.

- [x] `reports` model: persist the full structured output of each completed analysis (per-section: fundamentals, technical, news, sentiment, debate summary, risk, decision). *(worker ReportBuilder accumulates the event stream; migration 0002 with RLS)*
- [x] Ticker page `/research/[ticker]`: latest report rendered as an investment memo (exec summary → sections → decision box with rating, confidence, horizon, risks); history list of prior analyses. Frost-glass, serif display type, tabular figures.
- [x] Price chart on ticker page via TradingView Lightweight Charts (daily candles from the data provider, cached in Redis 15min). **DoD:** chart renders offline from cache when provider key is absent (stub candles in stub mode). *(AV → stub fallback verified; second fetch hits cache)*
- [x] PDF export of a report (server-rendered; brand header from tenant config). **DoD:** downloaded PDF matches memo content, carries the research-not-advice disclaimer. *(fpdf2; disclaimer verified in decompressed stream)*
- [x] Watchlist: `watchlists`/`watchlist_items` tables, add/remove from ticker page and a `/watchlist` view showing latest rating + last analysis time per ticker, "Run analysis" button.
- [x] Disclaimer component rendered on every research surface (required by upstream framing). *(components/Disclaimer.tsx on research + watchlist; global footer everywhere)*

---

## Phase 4 — Command Center v2

**Context:** the centerpiece. Phase 0 shipped the plumbing view; make it the "watch your hedge fund work" experience.

- [x] Agent pipeline visualization: five stages as nodes (Analysts → Debate → Trader → Risk → PM), live state (pending/active/done), animated with Framer Motion, reduced-motion respected. *(useReducedMotion gates all animation)*
- [x] Debate view: bull vs bear transcript, round-by-round, side-by-side columns with stance color coding. *(verified in browser)*
- [x] Decision panel: five-tier rating dial, confidence, proposal details, risk team verdict. *(SVG confidence dial; trader proposal + risk verdict strips)*
- [x] Run history + re-run with different depth (`max_debate_rounds`) from the UI. *(per-run config_snapshot, allowlisted 1-3, verified: rounds=1 run produced exactly one debate round)*
- [x] Live cost ticker during a run (from Phase 1 cost events). *(sums agent.completed cost_usd live; stub costs today, real costs when Phase 1 unblocks)*
- [x] Mobile layout pass for the Command Center (single-column timeline). *(verified at 454px: lanes, debate, decision all stack)*

---

## Phase 5 — Notifications (MVP channel set)

**Context:** roadmap puts push + email for completed analyses in MVP. Build the dispatcher slim and custom first (Redis-backed); adopt Novu later only if channel count grows.

- [x] Notification core: `notifications` table (type, payload, read_at), `notification_preferences` (per type × channel), dispatcher service in worker consuming internal events. *(migration 0004; slim dispatcher in worker/notify.py — prefs, quiet hours, daily cap, never raises into the run)*
- [x] In-app center: bell + unread badge + feed drawer; mark-read; realtime via existing SSE hub (user-scoped channel). *(verified in browser: badge updated live without reload)*
- [!] PWA + Web Push: service worker (hand-rolled push receiver + offline shell; Serwist deferred to Phase 14 per rule 6), install manifest, VAPID keys in env, `push_subscriptions` table, subscribe/unsubscribe UI in settings. **DoD:** analysis completes with the tab closed → OS notification arrives, click deep-links to the report. *(BLOCKED on manual check: full stack implemented incl. 410-pruning; OS-level delivery needs a real browser granting notification permission — enable in Settings → Notifications and run an analysis.)*
- [x] Email via SMTP-first (MailHog in dev compose — verifiable without external accounts; Resend via RESEND_API_KEY switch; React Email deferred with Serwist per rule 6): branded analysis-complete + signal templates from tenant config. *(MailHog delivery + preference suppression covered by integration tests; per-type unsubscribe links land with the template editor in Phase 9)*
- [x] Preferences UI: per-type, per-channel toggles; quiet hours with timezone; server-side frequency cap. *(matrix + quiet hours + max/day at /settings/notifications; cap enforced in dispatcher via Redis)*
- [x] Notification types wired: analysis.completed, analysis.failed, watchlist signal (stub trigger until Phase 8 signals exist). *(signal = conviction verdicts (≠3/5) on watched tickers, tenant-wide; integration-tested)*

---

## Phase 6 — Executive Dashboard + Portfolio Intelligence (manual)

- [x] Portfolio schema: `portfolios`, `holdings` (ticker, qty, cost basis, opened_at), manual CRUD UI + CSV import with column mapping and validation preview. *(migration 0005 w/ RLS; client-side CSV parse → column-map UI → dry_run validation → commit; sector is user-supplied until a fundamentals provider lands)*
- [x] Valuation job: nightly + on-demand pricing of holdings (cached quotes), snapshots into `portfolio_snapshots` for performance curves. *(harmony_core.valuation shared by API + worker arq cron 21:10 UTC, idempotent upsert; marketdata moved to core)*
- [x] Executive Dashboard `/`: portfolio value, daily P&L, monthly performance sparkline, allocation donut, concentration warnings, watchlist strip with latest AI ratings, "active analyses" panel. *(single /v1/dashboard aggregate; launcher folded in; verified in browser with live AV pricing)*
- [x] Risk metrics: exposure by sector, top-position concentration %, simple diversification score; Sharpe from snapshot series once ≥30 days of data (show "collecting data" state before). *(1-HHI diversification; sector chips; collecting-data state verified)*
- [x] AI-vs-holdings view: latest decision rating for each held ticker, flag divergences ("You hold X, PM rating is 2/5"). *(verified: held ticker rated 2/5 → dashboard divergence banner with review link)*

---

## Phase 7 — Analytics & observability

**Context:** [parallel-ok] with Phase 6 — different files, no schema collisions. **DEFERRED by user (2026-07-11): schedule after the launch-critical phases; most tasks also need external accounts (Sentry/PostHog/Langfuse).** Exception already shipped elsewhere: per-tenant spend-cap groundwork lands with the admin panel's LLM config.

- [ ] Sentry: web + api + worker, release tagging in CI, PII scrubbing (mask tickers optional, mask emails mandatory).
- [ ] Langfuse (self-host container in compose `observability` profile): trace every real engine run — per-agent spans, tokens, cost, tenant tag. **DoD:** one real run visible as a full trace tree.
- [ ] PostHog: init in web with autocapture off for inputs; typed events — `analysis_requested`, `analysis_completed_viewed`, `report_exported`, `watchlist_added`, `notification_clicked`, `signal_acted_on` (reserved). Session replay with financial-value masking.
- [ ] OpenTelemetry traces api→redis→worker with analysis_id correlation; structured JSON logs everywhere.
- [ ] Operator metrics endpoint + minimal internal dashboard: analyses/day, success rate, avg cost, p95 duration, per-tenant spend.
- [ ] Per-tenant LLM spend caps: monthly USD cap in tenant_settings, enforced pre-enqueue; `spend.cap_reached` notification.

---

## Phase 8 — Trade Ideas Center + signals

- [x] Signal model: derive buy/sell/watch signals from completed decisions (rating thresholds + confidence), with entry zone, stop-loss, take-profit, position-size suggestion from the Trader/Risk structured outputs; `signals` table with lifecycle (active → triggered/expired). *(migration 0007; ≥4→buy ≤2→sell 3+conf≥.75→watch; coherent proposal levels else % fallbacks, mirrored for shorts; expiry parsed from horizon)*
- [x] `/ideas` page: active signals ranked by conviction, each card showing reasoning, evidence links to the source report, risk factors, time horizon, and the mandatory disclaimer. *(entry/stop/target rails; active/closed views; verified in browser incl. mirrored sell rails)*
- [x] Price-alert engine: worker cron checks watchlist/signal levels against quotes (entry zone reached, stop proximity); emits notification events (Phase 5 channels light up for real). *(10-min cron + on-demand admin trigger; one-shot flags — duplicate-alert test passes; price_alert type added, quiet-hours exempt)*
- [x] Outcome tracking: when a signal expires or triggers, record realized move vs signal for Phase 10 accuracy stats. *(close on target/stop/expiry; realized_move_pct sign-adjusted for shorts; win/loss/neutral at ±1%; watcher notified of outcome — covered by lifecycle test)*

---

## Phase 9 — Billing, tiers, and admin panel

**Context update (user, 2026-07-11): billing/tiers/pricing DEFERRED — build only the admin panel + audit log now.**

- [ ] *(DEFERRED)* Stripe: products for Free/Pro/Professional/Institutional, checkout + customer portal, webhook handler (subscription state → `tenant_subscriptions`).
- [ ] *(DEFERRED)* Feature gate service (server-side, single source of truth): analyses/month quota, debate depth cap, PDF export, push channels, Strategy Lab access, seat count. Gates enforced in API, mirrored as UI locks with upgrade CTA.
- [x] Admin panel `/admin` (admin/super_admin): user + membership management, tenant branding editor (live theme preview), LLM provider/model config per tenant with cost-tier presets, data-provider keys (encrypted at rest), notification template editor, usage view (basic counts/cost until Phase 7 lands). *(migration 0006; tenant LLM config feeds real-engine runs; templates render into emails with variable whitelist; keys AES-GCM write-only; 6 admin integration tests)*
- [x] Audit log of all admin actions (`audit_log` table, immutable insert-only). *(DB-grant enforced: DELETE as harmony_app → permission denied, covered by test)*
- [ ] *(DEFERRED)* Pricing page (public, tenant-branded) with tier comparison; PostHog A/B flag scaffold on copy.

---

## Phase 10 — Agent Performance Analytics + Market Intelligence Hub

- [x] Performance module `/performance`: from `decisions` + realized returns (Phase 1 ingestion + Phase 8 outcomes) — per-agent-stage accuracy trend, decision outcome distribution, realized alpha vs SPY per decision, signal effectiveness table, reflection excerpts ("what the fund learned"). *(built on signal outcomes: distribution, by-rating effectiveness, monthly trend, alpha table; per-agent trends + reflections marked pending in UI until Phase 1 decision-log ingestion unblocks)*
- [x] Backfill job: for aged decisions without outcomes, fetch realized returns and compute alpha. *(alpha computed at close + nightly backfill cron; shorts benchmarked vs −SPY, documented)*
- [x] Market Intelligence Hub `/markets`: index overview, sector rotation heatmap, fear/greed composite (documented methodology), economic calendar (provider TBD — pick free-tier-friendly source), trending tickers by analysis volume across the platform (anonymized). *(calendar = Alpha Vantage EARNINGS_CALENDAR, 24h cache, graceful 'unavailable' state; trending kept tenant-scoped — cross-tenant would fight RLS; fear/greed = breadth+momentum+calm composite with methodology in UI)*
- [x] Daily AI market brief: scheduled digest generated from the day's completed analyses + market data, delivered via Phase 5 digest channel (tier-gated Pro+). *(opt-in 'digest' type — absent pref = OFF; 11:00 UTC cron + admin trigger; tier gate attaches when billing un-defers; opt-in/off both covered by tests)*

---

## Phase 11 — Strategy Lab

- [x] Backtest engine wrapper: run the engine's decision logic over a historical date range for a ticker set (respecting the framework's backtesting date fidelity), sandboxed as long-running arq jobs with progress SSE (reuse hub). *(amended per rule 6: progress via 2s polling on the backtest row — the SSE hub is analysis-keyed; upgrade path noted. Stub runs use speed=0.01 inside backtests — no UX pacing needed)*
- [x] Strategy config model: saved strategies (tickers, cadence, depth, provider, sizing rules), versioned. *(same-name saves bump version; list shows latest per name + all versions; migration 0009)*
- [x] Results UI: equity curve vs SPY, drawdown, win rate, per-decision drill-in to the memo that drove it; compare two strategies side by side. *(curve overlay incl. compare-with; trades table with ratings; verified in browser)*
- [x] Guardrails: Institutional tier only, hard cost ceiling per backtest with pre-run estimate + confirm. *(BACKTEST_COST_CEILING_USD env, default $20 — over-ceiling and unconfirmed both 422, covered by tests; tier gate attaches when billing un-defers)*

---

## Phase 12 — Hardening & compliance

- [x] Security pass: dependency audit in CI (pip-audit, npm audit, fail on high), secret scanning, CSP + security headers on web, API fuzz of auth/tenant boundaries. *(gitleaks + pip-audit + pnpm audit CI jobs; CSP/security headers on web+api verified by tests; OpenAPI-driven authz sweep — caught and fixed one anonymous endpoint (vapid-public-key); malformed/alg=none tokens rejected)*
- [x] TOTP MFA (moved here from Phase 2): enroll/enable/disable endpoints, login requires code when enabled, settings UI. **DoD:** login without code → 401 mfa_required; with valid TOTP → token. *(pyotp; secret AES-GCM at rest; full-cycle test green)*
- [x] GDPR: user data export endpoint (JSON bundle), account deletion flow (cascade or anonymize decisions), data-retention config per tenant. *(export-v1 bundle; delete = FK cascade + analyses anonymized + JWT revocation via Redis denylist — revoked-token test green; retention_days on tenant_settings + nightly purge cron; Settings → Security UI)*
- [x] Broker-adjacent guardrails: confirm zero order-execution code paths; disclaimers audited on every recommendation surface; add `/legal` page templated per tenant. *(OpenAPI sweep asserts no order/execute/transfer-shaped routes; disclaimer asserted in served HTML; tenant-branded /legal linked from the global footer)*
- [x] Load test: 50 concurrent stub analyses + 500 SSE subscribers on a laptop-class box; fix backpressure issues (event batching, replay pagination). *(scripts/loadtest.py: PASS — 50/50 created p95 3.6s, 500/500 subscribers to terminal, 20.5k events, 0 errors on a 2-core VM. Real fix found: SSE endpoints must not use the TenantSession dependency — FastAPI holds generator deps open for the stream's life, pinning a pooled DB connection per subscriber; pool made env-tunable)*
- [x] Chaos check: kill each service under load, verify graceful degradation + recovery (worker resume from Phase 1, SSE reconnect replay). *(scripts/chaos.sh: api restart mid-stream → Last-Event-ID replay to terminal PASS; worker kill → stuck-run reaper fails it cleanly PASS; redis + postgres restarts → full recovery PASS; restart: unless-stopped on all services. Checkpoint resume itself remains Phase 1-blocked)*

---

## Phase 13 — Production deployment

- [ ] Production compose profile: resource limits, healthchecks, restart policies, log rotation; Caddy/Traefik reverse proxy with per-tenant custom domains + auto-TLS.
- [ ] Coolify/Dokploy single-VPS deployment guide, tested on a fresh VM end-to-end.
- [ ] Cloud path: Vercel (web) + Fly/Railway (api+worker) + Neon + Upstash — env matrix documented, deploy scripts.
- [ ] CI/CD: on main — test, build images, push to registry, deploy staging, smoke test (health + stub analysis), manual gate to prod.
- [ ] Backups: nightly Postgres dump + restore drill documented and rehearsed once.
- [ ] Ops runbook: common failures, key rotation, spend-cap incidents, scaling workers.

---

## Phase 14 — Launch polish

- [ ] Public landing page (tenant-branded, configurable copy blocks), onboarding flow (first analysis in <2 minutes: pick ticker → watch Command Center → get push notification).
- [ ] Empty states, loading skeletons, and error states audited across all modules.
- [ ] Accessibility pass: keyboard nav, contrast on frost-glass surfaces, aria on live regions (SSE updates).
- [ ] Docs: user guide, self-hosting guide, white-label guide (how a client rebrands in 30 minutes).
- [ ] Final E2E suite (Playwright): signup → analysis → report → watchlist → notification → billing upgrade, run in CI against the compose stack.

---

## Standing backlog (schedule when prerequisites land)

- Broker connections via SnapTrade/Plaid (after Phase 6; compliance review first)
- Novu adoption if channels exceed push+email+in-app
- pgvector similarity search over past research ("find similar setups")
- Telegram/Discord webhook channel
- Ollama local-model profile documented for self-hosters
- Multi-language UI (framework already supports multi-language outputs)
- TradingView alert webhooks: users' Pine strategies on tradingview.com POST alerts to our API, ingested as external signals next to AI ideas. (Pine cannot execute outside TradingView — no API exists; their Advanced Charts library is a separate gated license and also has no Pine execution.)
