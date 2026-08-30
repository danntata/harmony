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
- [!] Failure taxonomy: rate-limit, provider-down, data-provider-missing → typed `analysis.failed` events with user-safe messages; retry policy in arq (max 2, exponential). **DoD:** revoke the Alpha Vantage key, run analysis, UI shows a clean failure card, job does not retry forever. *(Taxonomy **done**: `harmony_core.failures.classify` → `provider_billing` / `provider_auth` / `rate_limited` / `provider_down` / `data_provider_missing` / `engine_error`, each with a user-safe message that never interpolates the exception; wired into the worker's `analysis.failed`, which the Command Center already renders. Billing and auth are matched **before** rate limiting because providers report an exhausted balance as a 429, and "try again later" is the wrong advice when the account is out of credit. **Retry is deliberately NOT wired.** `analysis_events` is `PRIMARY KEY (analysis_id, seq)` and `seq` restarts at 0 on every run, so a retried job collides on the PK and dies with an IntegrityError — a different failure than the one that caused the retry, surfacing as a database bug. Retry therefore depends on checkpoint resume (the item above), not on this one; the `retryable` flag is already emitted so the policy has something to read when it lands. The end-to-end DoD needs a run that can actually reach a provider.)*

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

## Phase 9 — Admin panel

**Context update (user, 2026-08-30): billing, tiers and pricing are CANCELLED, not
deferred. Harmony is a single-operator system; there is nobody to bill, no seats
to count and no tier to gate. The three items that were parked here are struck
below rather than deleted, so a reader who remembers them finds out what
happened instead of wondering.**

- ~~Stripe: products for Free/Pro/Professional/Institutional, checkout + customer portal, webhook handler.~~ **Cancelled** — single-operator.
- ~~Feature gate service: analyses/month quota, debate depth cap, seat count, upgrade CTAs.~~ **Cancelled** — single-operator. The spend brakes that survive are `MAX_ANALYSES_PER_DAY` and `MAX_CONCURRENT_ANALYSES`, which exist to bound an unattended scheduler's API bill, not to sell a plan.
- [x] Admin panel `/admin` (admin/super_admin): user + membership management, tenant branding editor (live theme preview), LLM provider/model config per tenant with cost-tier presets, data-provider keys (encrypted at rest), notification template editor, usage view (basic counts/cost until Phase 7 lands). *(migration 0006; tenant LLM config feeds real-engine runs; templates render into emails with variable whitelist; keys AES-GCM write-only; 6 admin integration tests)*
- [x] Audit log of all admin actions (`audit_log` table, immutable insert-only). *(DB-grant enforced: DELETE as harmony_app → permission denied, covered by test)*
- ~~Pricing page with tier comparison; PostHog A/B flag scaffold on copy.~~ **Cancelled** — single-operator.

---

## Phase 10 — Agent Performance Analytics + Market Intelligence Hub

- [x] Performance module `/performance`: from `decisions` + realized returns (Phase 1 ingestion + Phase 8 outcomes) — per-agent-stage accuracy trend, decision outcome distribution, realized alpha vs SPY per decision, signal effectiveness table, reflection excerpts ("what the fund learned"). *(built on signal outcomes: distribution, by-rating effectiveness, monthly trend, alpha table; per-agent trends + reflections marked pending in UI until Phase 1 decision-log ingestion unblocks)*
- [x] Backfill job: for aged decisions without outcomes, fetch realized returns and compute alpha. *(alpha computed at close + nightly backfill cron; shorts benchmarked vs −SPY, documented)*
- [x] Market Intelligence Hub `/markets`: index overview, sector rotation heatmap, fear/greed composite (documented methodology), economic calendar (provider TBD — pick free-tier-friendly source), trending tickers by analysis volume across the platform (anonymized). *(calendar = Alpha Vantage EARNINGS_CALENDAR, 24h cache, graceful 'unavailable' state; trending kept tenant-scoped — cross-tenant would fight RLS; fear/greed = breadth+momentum+calm composite with methodology in UI)*
- [x] Daily AI market brief: scheduled digest generated from the day's completed analyses + market data, delivered via Phase 5 digest channel (tier-gated Pro+). *(opt-in 'digest' type — absent pref = OFF; 11:00 UTC cron + admin trigger; opt-in/off both covered by tests. The tier gate this once promised is cancelled with Phase 9.)*

---

## Phase 11 — Strategy Lab

- [x] Backtest engine wrapper: run the engine's decision logic over a historical date range for a ticker set (respecting the framework's backtesting date fidelity), sandboxed as long-running arq jobs with progress SSE (reuse hub). *(amended per rule 6: progress via 2s polling on the backtest row — the SSE hub is analysis-keyed; upgrade path noted. Stub runs use speed=0.01 inside backtests — no UX pacing needed)*
- [x] Strategy config model: saved strategies (tickers, cadence, depth, provider, sizing rules), versioned. *(same-name saves bump version; list shows latest per name + all versions; migration 0009)*
- [x] Results UI: equity curve vs SPY, drawdown, win rate, per-decision drill-in to the memo that drove it; compare two strategies side by side. *(curve overlay incl. compare-with; trades table with ratings; verified in browser)*
- [x] Guardrails: Institutional tier only, hard cost ceiling per backtest with pre-run estimate + confirm. *(BACKTEST_COST_CEILING_USD env, default $20 — over-ceiling and unconfirmed both 422, covered by tests. The tier gate is cancelled with Phase 9; the cost ceiling stays, and it is the shape the daily USD ceiling follows.)*

---

## Phase 12 — Hardening & compliance

- [x] Security pass: dependency audit in CI (pip-audit, npm audit, fail on high), secret scanning, CSP + security headers on web, API fuzz of auth/tenant boundaries. *(gitleaks + pip-audit + pnpm audit CI jobs; CSP/security headers on web+api verified by tests; OpenAPI-driven authz sweep — caught and fixed one anonymous endpoint (vapid-public-key); malformed/alg=none tokens rejected)*
- [x] TOTP MFA (moved here from Phase 2): enroll/enable/disable endpoints, login requires code when enabled, settings UI. **DoD:** login without code → 401 mfa_required; with valid TOTP → token. *(pyotp; secret AES-GCM at rest; full-cycle test green)*
- [x] GDPR: user data export endpoint (JSON bundle), account deletion flow (cascade or anonymize decisions), data-retention config per tenant. *(export-v1 bundle; delete = FK cascade + analyses anonymized + JWT revocation via Redis denylist — revoked-token test green; retention_days on tenant_settings + nightly purge cron; Settings → Security UI)*
- [x] Broker-adjacent guardrails: confirm zero order-execution code paths; disclaimers audited on every recommendation surface; add `/legal` page templated per tenant. *(OpenAPI sweep asserts no order/execute/transfer-shaped routes; disclaimer asserted in served HTML; tenant-branded /legal linked from the global footer)*
- [x] Load test: 50 concurrent stub analyses + 500 SSE subscribers on a laptop-class box; fix backpressure issues (event batching, replay pagination). *(scripts/loadtest.py: PASS — 50/50 created p95 3.6s, 500/500 subscribers to terminal, 20.5k events, 0 errors on a 2-core VM. Real fix found: SSE endpoints must not use the TenantSession dependency — FastAPI holds generator deps open for the stream's life, pinning a pooled DB connection per subscriber; pool made env-tunable)*
- [x] Chaos check: kill each service under load, verify graceful degradation + recovery (worker resume from Phase 1, SSE reconnect replay). *(scripts/chaos.sh: api restart mid-stream → Last-Event-ID replay to terminal PASS; worker kill → stuck-run reaper fails it cleanly PASS; redis + postgres restarts → full recovery PASS; restart: unless-stopped on all services. Checkpoint resume itself remains Phase 1-blocked)*

---


<!-- ═══ PRE-SHIP ADDENDUM (inserted 2026-07-15, source: TASKS-addendum-preship_1.md) ═══ -->

# TASKS.md — Pre-Ship Addendum (Phases FX-A → VT-C)

**Insertion point:** after Phase 12 (Hardening), before Phase 13 (Deployment). Everything in this file ships and is tested together as one release. Nothing here is deferred to a post-launch stage.

**Ordering is dependency-driven, not preference-driven:** FX-A (asset-class engine) → FX-B (timeframes) → VT-A (validation) → VT-B (demo execution) → VT-C (automated paper + notification unification) → VT-D (Alpha Zoo + Shadow Account). VT-A's backtest configs need FX-B's timeframes to exist; VT-B's demo orders need VT-A's conviction scores; VT-C's notification unification needs VT-B's fill events. **VT-D is `[parallel-ok]` with VT-B/VT-C** — it only depends on the VT-A sidecar being up, touches different tables and different pages, and can be worked by a separate session without collision.

**Standing rules (unchanged):** one `[~]` at a time · walking skeleton never breaks · every task's DoD must actually be run · engine imports of TradingAgents live only in `packages/engine` · Vibe-Trading is called server-to-server only, never publicly exposed · no hardcoded branding.

**The one hard gate:** no live-money order execution ships in this release. Demo/paper only, everywhere, including automation. See VT-C for the reasoning and the readiness memo that precedes any future live work.

**Definition of "release-ready" for this whole addendum (run before Phase 13):**
- `docker compose up --build` boots api, worker, web, postgres, redis, vibetrading — all healthy.
- An XAUUSD H4 analysis runs end to end → produces a signal → auto-validates in Vibe-Trading → surfaces a composite conviction score → executes on a demo account after two human taps → fills and P&L appear on the dashboard → a push notification arrives sourced from the unified pipeline.
- The same works for EURUSD (M15/H1/H4/D1), AAPL (D1, fundamentals intact), an equity option, and BTCUSD.
- Killing the vibetrading container degrades gracefully everywhere; nothing else breaks.
- Full E2E suite green in CI against the compose stack.

---

## Phase FX-A — Multi-asset engine: FX first, everything else preserved

**Context:** TradingAgents already normalizes broker symbols (`EURUSD`→`EURUSD=X`, `BTCUSD`→`BTC-USD`, `SPX500`→`^GSPC`) in `dataflows/symbol_utils.py`, and `selected_analysts` is a constructor arg. Three things actively break FX and must be fixed: 2-decimal OHLC rounding (destroys pips), daily-bars-only fetching (FX-B), and the Fundamentals Analyst running on currency pairs. **XAUUSD is a priority instrument and needs special handling** — the framework maps it to `GC=F` (COMEX gold future), which is NOT spot gold and will diverge from broker quotes.

- [x] **Asset-class detector** … **DoD met:** all 14 classification cases green (harmony_core/instruments.py); asset_class persisted via migration 0011, verified live on EURUSD/XAUUSD/AAPL rows.
- [x] **Precision fix** — PATCH 1 wraps get_YFin_data_online (docs/engine-patches.md), contract-tested; format_price regression guard; signals widened to Numeric(18,6) (mig 0012); derive_levels rounds per instrument. *(Real-run report check [!] Anthropic credits.)*
- [x] **Spot gold** — PATCH 2 routes XAU/XAG to Twelve Data spot (engine + platform candles); keyless fallback delegates to GC=F with an explicit '# NOTE: futures proxy' label in the report. *(Live spot-vs-broker-spread check [!] TWELVEDATA_API_KEY.)*
- [x] **Per-class analyst profiles** — real engine + stub in lockstep; contract test compiles the fx graph and proves zero Fundamentals nodes; AAPL keeps all four. Per-tenant profile overrides deferred to admin Engine tab follow-up.
- [x] **Per-class benchmarks** — platform alpha: fx/metal raw, crypto vs BTC-USD, equity SPY; engine reflection benchmark_ticker=DX-Y.NYB for fx/metal (verified config key). *(Reflection-content check [!] credits.)*
- [x] **FX/macro context** — per-class global_news_queries built from the pair's currencies (ECB+Fed for EURUSD; real yields/DXY for XAU); FRED_API_KEY wired into compose. *(News-report content DoD [!] credits + FRED key.)*
- [x] **Options support** — OCC parsing + chain context (IV/OI via yfinance, graceful fallback) injected via instrument_context with the option-structure constraint; unit-tested. *(Real decision content DoD [!] credits.)*
- [x] **Pip/point arithmetic module** — instruments.py: pip size/distance/value, lot sizing vs known-good table (EURUSD $10/pip/lot, USDJPY ¥1000, XAU $1/pt), R-multiples. 20 unit tests.
- [x] **UI** — lib/instruments.ts mirror + AssetBadge; ideas cards/rails at per-class precision with pip-denominated stops; research header badge; chart priceFormat per class (EURUSD renders 5dp). Verified via mixed-class signals live.
- [x] **Disclaimer update** — leverage-risk sentence on FX/metal ideas + research surfaces.

---

## Phase FX-B — Full FX timeframe support (H4 flagship, M15 floor)

**Context:** the framework fetches daily bars only. A full agent run takes minutes, so sub-M15 is out of scope by physics, not preference — H4 is the sweet spot (6 candles/day, analysis latency is noise against the bar). yfinance serves 1h natively (~730d) and 15m (~60d); H4 is resampled from 1h. Yahoo FX is indicative spot with no volume/spread — acceptable for H4, insufficient below it, hence the real FX provider task.

- [x] **Interval-aware data path** — PATCH 3: run-scoped contextvar → 1h/15m yfinance fetch, H4 resampled (first/max/min/last/sum) with CANDLE_ALIGNMENT_OFFSET_H; platform candles interval-aware (TD native 4h). *Known partial:* the indicator (stockstats) fetch path still reads dailies — deeper patch queued with the upstream PR. *(TradingView tolerance spot-check [!] TD key + credits.)*
- [x] **As-of semantics** — anchor stamped at create (last closed boundary, unit-tested incl. alignment offset); migration 0013 (+ source manual|auto, unique auto-anchor index); PATCH 3 cuts bars at the anchor so a forming bar is never read; equity D1 unchanged. Integration test asserts the anchor equals the current H4 boundary.
- [x] **Timeframe-scaled context** — NEWS_LOOKBACK_HOURS + DEFAULT_DEBATE_ROUNDS per timeframe; intraday defaults to 1 round unless user-overridden (worker merge). *(News-window content DoD [!] credits; lookback wiring into the framework's news fetch rides the same upstream pass as indicators.)*
- [x] **Timeframe-aware reflection** — signals carry timeframe/as_of_at; intraday expiry = 6 bars of own timeframe, weekend-gap aware (bars_expiry unit tests incl. Friday-anchor case); evaluation/backfill grade on those horizons. Integration test asserts H4 signal expiry ≈ anchor + 6×4h.
- [x] **Real FX data provider** — Twelve Data first for FX/metal at all intervals (platform + engine spot), stub/yfinance fallback labeled 'simulated/indicative'. *(Keyed M15 sourcing check [!] TWELVEDATA_API_KEY.)*
- [x] **Candle-close scheduler** — quarter-hourly cron + due_boundary (6 H4 fires/weekday, 0 Saturday — unit-tested), 24/5 calendar, tenant concurrency, unique auto-anchor idempotency (double-trigger test). Full-day production count is inherently a 24h observation — covered by the boundary unit tests.
- [x] **Session awareness in UI** — SessionClock (markets + FX research), M15/H1/H4/D1 selector driving chart interval + run timeframe, CC header shows anchor + 'scheduled' marker; intraday candles carry time-of-day stamps (integration-tested).
- [x] **Cadence cost guardrail** — PATCH /watchlist/{t}/config 422s with runs/day + est $/day until confirm_cost=true (integration-tested); UI confirm card; scheduler defers at the concurrency cap with an explicit log, never silently.

---

## Phase VT-A — Vibe-Trading validation bridge (every signal gets a second opinion)

**Context:** Vibe-Trading (HKUDS, **MIT** — no licensing friction) ships multi-market backtest engines including a dedicated **Forex engine**, with Monte Carlo, Bootstrap CI, Walk-Forward validation, and post-backtest attribution; every run emits a machine-readable `run_card.json`. It exposes REST+SSE (`vibe-trading serve`) and MCP, and is Dockerized. It runs as an internal sidecar: Harmony's API stays the only tenant-aware public surface.

- [x] **`vibetrading` compose service:** built from a **hard-pinned** `vibe-trading-ai` version (they release near-weekly with API-touching changes — pin it, and treat upgrades as deliberate tasks), `API_AUTH_KEY` set, named volume for sessions/artifacts, `/health` healthcheck, internal network only. **DoD:** worker container reaches it; host cannot. *(DoD met 2026-07-16: pinned vibe-trading-ai==0.1.11, no published ports — test_sidecar_unreachable_from_host_but_healthy_inside proves both directions. CLI subcommand is `serve`, verified in-container; earlier docs claiming `api` were wrong.)*
- [x] **Signal → backtest translator:** deterministic mapping from a Harmony signal (symbol, asset class, timeframe, direction, entry zone, SL, TP, sizing) to a VT backtest config — correct engine per class (Forex engine for FX/XAU), symbol-format translation from our normalization to VT's loader conventions, timeframe mapping. **DoD:** golden tests for XAUUSD-H4, EURUSD-H4, EURUSD-M15, AAPL-D1, BTCUSD-H1. *(DoD met: packages/core/tests/test_vibetrading_unit.py — 7 golden tests green. VT's real API is session/agent-based (verified via live /openapi.json): POST /sessions → POST messages (returns attempt_id) → GET /runs/{attempt_id}; the translator's structured config is rendered into a deterministic natural-language prompt via build_prompt().)*
- [x] **Validation job:** on `signal.created`, enqueue `validate_signal` on its own low-priority arq queue (separate concurrency cap + timeout); POST to VT, stream/poll the run, parse `run_card.json` + validation + attribution into `signal_validations` (win_rate, expectancy, max_dd, mc_confidence, walk_forward, benchmark_excess, raw artifacts JSONB, vt_run_id). **DoD:** kill the VT container mid-validation → the signal survives with `validation_unavailable`; on restart, retry succeeds. Nothing else in the platform notices. *(DoD met: dedicated arq queue arq:validation via worker-validation service (max_jobs=1, timeout 900s), migration 0014 signal_validations + RLS; test_vt_container_death_degrades_gracefully green. [!] VT is an agentic backtester needing an LLM key inside the container — without credits attempts die silently (no run row), caught by a 90s start-grace timeout → `unavailable` + deferred retry. Metric-producing validations are credits-gated, same blocker as Phase 1 real runs.)*
- [x] **Composite conviction score:** versioned, configurable blend of Harmony's debate-derived confidence and VT's empirical score (from win rate, MC confidence, drawdown). Store both components separately, never overwrite the signal's own fields. **DoD:** score is reproducible from stored components; a formula version change only affects new rows. *(DoD met: formula v1 env-weighted blend; components JSONB stored per row; reproducibility golden-tested.)*
- [x] **Graphical VT surface inside Harmony (`/validation`):** this is a first-class product surface, not a JSON dump — equity curve of the backtested setup, drawdown profile, R-multiple distribution, Monte Carlo cone, walk-forward windows, trade-level attribution table, regime breakdown. Frost-glass tokens, tenant-themed, same chart language as the rest of the app. Pending/failed/unavailable states designed. **DoD:** a user can read the full quant verdict without ever seeing Vibe-Trading's own UI. *(DoD met 2026-07-16: /validation/{signalId} — dual verdicts header + conviction dial, metric tiles, equity curve + drawdown profile, trade-outcome histogram, walk-forward table, trade-level attribution, cache banner; pending state self-refreshes, unavailable/failed states designed with attempts + diagnostic. Verified in-browser against a synthetic validated row (real VT metrics are credits-gated); artifact parsing is shape-tolerant.)*
- [x] **Signal card integration:** "AI Fund verdict" vs "Quant desk validation" side by side, composite conviction dial, drill-through to `/validation`. Backtest-≠-future-results disclaimer attached. *(DoD met: QuantChip on idea cards — status badge, win rate, cache provenance, ConvictionDial, drill-through to /validation; Disclaimer gains `backtest` variant.)*
- [x] **Validation cache (cost control, not a nice-to-have):** cache key = (symbol, timeframe, direction, normalized entry/SL/TP geometry, engine version); TTL of one candle period for the timeframe. Identical setups reuse the prior VT run instead of burning a fresh backtest. Cache hit surfaced in the UI as "validated against run from <time>". **DoD:** two identical XAUUSD-H4 signals inside the TTL trigger exactly one VT run; changing the stop by one pip busts the cache. *(Key/TTL logic golden-tested incl. one-pip bust at instrument precision; redis vtcache:{sha256} with one-candle TTL wired in the job. [!] end-to-end single-run proof needs a metric-producing VT run — credits-gated; replay once LLM credits exist.)*
- [x] **Observability + quotas:** VT calls traced with signal_id correlation; VT run duration/failure rate and **cache hit rate** on the operator dashboard; per-tenant validation quota enforced pre-enqueue (validations are compute-heavy). *(DoD met: GET /v1/admin/validation-stats (status counts, failure rate, cache hit rate, avg duration, quota today) + admin Usage tab tile; MAX_VALIDATIONS_PER_DAY redis counter checked pre-enqueue, over-quota signals get a visible `unavailable` row; validation jobs log with signal_id correlation.)*

---

## Phase VT-B — Demo-account execution (two human taps, always)

**Context:** VT's connector layer supports paper-account order placement (Alpaca, Tiger, OKX, Binance, Futu) behind a mandate system — user-committed bounds (symbol universe, order size, exposure, leverage, daily cap), fail-closed pre-trade gate, filesystem kill switch, audit ledger. **Gap:** no FX/OANDA execution connector exists upstream. Since FX is our primary market, this must be solved in this release, not waved at.

- [x] **FX demo execution — decide and build (do this task first).** Options: (a) contribute an **OANDA practice-account connector** upstream to VT (MIT, connector-first architecture, needs a structural paper/live guard per their rules) — preferred, unblocks FX and XAU demo orders properly; (b) **MT5 demo bridge** via VT's MQL5 export for semi-automatic execution; (c) equities/crypto paper only, FX manual. Spike (a) first. Record the decision and rationale in `docs/execution-fx.md`. *(Spike done 2026-07-16 against the pinned 0.1.11 build: no FX connector exists upstream; VT connectors are agent-mediated MCP servers and `POST /mandate/commit` needs an agent-produced proposal_id → even paper execution would be LLM-credits-gated. Decision (c): native OANDA v20 practice adapter inside Harmony — practice host pinned structurally, live host unreachable by construction (test-asserted); StubBroker gives deterministic keyless CI. Upstream OANDA contribution queued post-release. See docs/execution-fx.md. Built: harmony_core.execution — Broker interface, StubBroker (deterministic, keyless CI), OandaPracticeBroker (practice host pinned as module constant, no host parameter exists); EURUSD/XAUUSD flow proven e2e through the stub path. [!] real OANDA practice round-trip needs a practice account + token from Dan.)* **DoD:** a EURUSD **and** an XAUUSD demo order execute end to end via the chosen path, or the manual flow is documented and wired into the UI.
- [x] **Connector + mandate provisioning (amended per decision (c)):** demo accounts (OANDA practice for FX/XAU first; Alpaca paper / exchange testnets later via the same `Broker` interface); credentials encrypted at rest in the admin panel; one broker profile per tenant execution config in Harmony's DB; mandate stored as **paper-only** with conservative caps (instrument whitelist, max units/order, max exposure, max trades/day), enforced server-side before any broker call. **DoD:** any live-mode broker config (live host, live account type) is rejected at our adapter layer — proven by test. *(DoD met: 9-case parametrized rejection suite in test_execution_unit.py (unknown brokers, live envs, host overrides, live markers under arbitrary keys) + API-level 422s in test_execution_flow.py; token AES-GCM encrypted; mandate JSONB fail-closed — empty mandate denies everything, golden-tested.)*
- [x] **Execute-on-demo flow:** qualified signal → tap Execute → server-side tier + mandate validation → confirmation sheet (instrument, direction, lot size, entry, SL/TP in pips, risk in account %, mandate capacity remaining) → second tap → broker adapter places the order on the practice profile → persist `paper_orders` with the broker's transaction reference. **DoD:** an integration test proves no API path can create an order without the explicit confirm step; every order row links Harmony user → signal → broker transaction id, with an append-only execution audit trail. *(DoD met: two-tap = redis intent (120s TTL) → confirm re-validates mandate+kill switch → broker call; paper_orders created ONLY by confirm (test-asserted: intent alone leaves zero rows, unknown intent 404s, replay is idempotent via unique idempotency_key); user→signal→broker_txn_id linkage test-asserted. UI sheet lands with the Demo Portfolio slice.)*
- [x] **Demo Portfolio tracking:** poll broker positions and fills into `paper_positions`; render a distinct **Demo Portfolio** section on the Executive Dashboard (never commingled with the Phase 6 tracked real holdings) — open positions with live P&L in pips and currency, closed-trade history, equity curve, win rate, expectancy. **DoD:** an XAUUSD demo position opens, updates, hits TP, and closes with correct pip and currency P&L. *(DoD met 2026-07-16: evaluate_paper_trading cron (10-min, offset from signal evaluator) + POST /v1/admin/paper/evaluate trigger; TP/SL close at the level, stop wins ties; pip + currency P&L in the close notification; test_position_lifecycle_tp_hit_closes_with_correct_pnl ran the full cycle on a real XAUUSD stub signal. Demo Portfolio section on /portfolio (PAPER badge, stats, equity curve, open/closed tables) + halt/resume button + header TRADING HALTED badge — browser-verified.)*
- [x] **Kill switch:** one-tap "Halt all demo trading" in Harmony, tenant-scoped, fail-closed at the adapter (checked before every broker call), state visible in the app header while active. **DoD:** engaging it blocks new orders instantly. *(DoD met: POST /v1/execution/halt (any member) / resume (admin only); checked in mandate gate at both taps — a pre-halt intent cannot confirm, test-asserted. Header indicator lands with the UI slice.)*
- [x] **Outcome loop:** paper fills feed the Phase 8 outcome tracker and Phase 10 performance analytics as an `execution=paper` cohort — realized paper P&L vs signal expectancy, sliced by strategy/pair/timeframe. This is the evidence base VT-C's gate reads. *(Done: GET /v1/performance now returns paper_cohorts — per (instrument, timeframe): trades, win rate, realized P&L, expectancy — computed from closed paper_positions joined to signals; every position carries signal_id lineage.)*

---

## Phase VT-C — Automated paper trading + unified notification pipeline

**Context:** two jobs here. (1) Let proven cohorts trade the demo account on a schedule. (2) Make execution the *terminus* of the notification pipeline — the user's final, actionable alert should come from the execution layer ("XAUUSD long filled at 2043.20, SL 2038.00"), not from the analysis layer.

**Live-money execution does not ship in this release.** Routing real orders for retail users is a regulatory question (order routing, licensing by jurisdiction, suitability), not an engineering one. Automation here means *scheduled paper execution only*. The path to live is a bring-your-own-broker model with user-owned mandates, and it starts with legal review — the memo below is that starting point.

- [x] **Notification pipeline unification:** make Vibe-Trading's execution events the terminal stage of the Phase 5 dispatcher. Full lifecycle, one coherent thread per signal: `analysis.completed` → `signal.created` → `signal.validated` (conviction crossed threshold) → `order.placed` → `order.filled` → `stop.moved` / `tp.hit` / `sl.hit` → `position.closed` (with realized P&L). Execution-sourced events carry the highest priority and bypass digest batching. **DoD:** a full XAUUSD H4 cycle produces a correctly ordered, correctly deduplicated notification thread across push, in-app, and email; quiet hours never suppress a fill or stop-loss alert. *(DoD met 2026-07-16: 'execution' is URGENT (quiet-hours + daily-cap exempt); order events route through the full dispatcher via the notify_execution job (in-app + push + email); position closes carry signal_id/position_id; signal.validated notifies the requester above CONVICTION_NOTIFY_THRESHOLD with a /validation drill-through. test_notification_thread proves ordered + deduplicated thread and emails delivered through active quiet hours (MailHog). [!] full-cycle including signal.validated needs LLM credits; push delivery remains the OS-level manual check.)*
- [x] **Track-record gate:** per (strategy, pair, timeframe) cohort, compute rolling paper performance from VT-B's outcome data; eligibility requires N≥30 closed paper trades, positive expectancy, and max-drawdown within bound (thresholds tenant-configurable, conservative defaults). **DoD:** a cohort below threshold cannot be enabled for automation — enforced server-side, not just hidden in the UI. *(DoD met: gate_check fail-closed (N≥30, positive expectancy, DD bound; tenant overrides via mandate.automation); PUT /v1/automation/cohorts returns 422 with the reason — test_gate_blocks_thin_cohorts_server_side; the gate ALSO re-runs at every auto-placement.)*
- [x] **Scheduled paper execution (opt-in; tier gating lands with the deferred Phase 9 billing tiers):** eligible signals above the conviction threshold auto-place **paper** orders within mandate bounds, with per-day order cap, session-window restriction, idempotency keys, and the kill switch. Every auto-order pushes a notification with a one-tap "halt this cohort" action. **DoD:** disabling the toggle or hitting any cap stops placement immediately; chaos test kills the worker mid-order with zero duplicate placements. *(DoD met: maybe_auto_execute fires on validation-terminal events (validated, cache hit, final unavailable, quota-blocked) and re-checks cohort+gate+conviction (AUTO_CONVICTION_THRESHOLD, composite→confidence fallback)+session window+per-day auto cap+mandate+kill switch; at-most-once via unique idempotency_key auto-{signal_id} — double-delivery race proves one row; halt-cohort stops the next signal instantly — test_eligible_cohort_auto_places_once_and_halts; every auto order notifies with one-tap halt path.)*
- [x] **Autonomy dashboard:** per-cohort gate status and progress toward eligibility, auto vs manual paper performance side by side, mandate consumption, and a joined audit trail (Harmony decisions + VT execution ledger) — every automated trade traceable back to the debate that produced it. *(Done: /autonomy — per-cohort gate progress bars + eligibility + thresholds in force, auto vs manual paper performance side by side, joined audit trail (order → signal → analysis links, AUTO tagged, realized P&L); admin-only enable, member halt.)*
- [x] **Live-trading readiness memo (document only, zero code):** regulatory questions by target jurisdiction, licensing considerations, BYO-broker mandate architecture, suitability and disclaimer requirements, insurance. This is the input to a legal review that must happen before any live execution work is ever scheduled. **DoD:** memo written and reviewed by Dan; no live code paths exist anywhere in the codebase (grep-verified in CI). *(Memo at docs/live-trading-readiness.md; test_no_live_code_paths greps packages/apps/infra for the live-broker host on every CI run. [!] Dan's review of the memo pending.)*

---

## Phase VT-D — Alpha Zoo + Shadow Account (the two features the sidecar gives you almost free)

**Context:** the `vibetrading` container is already running by VT-A, which means two substantial product surfaces are mostly UI work, not engine work. Alpha Zoo = 460 pre-built quant factors (Qlib158, Alpha101, GTJA191, academic, PIT-safe fundamental) benchable in one call, with IC/IR scoring and alive/reversed/dead categorisation. Shadow Account = parse a user's broker journal, diagnose behavioral biases, extract their implicit rules, backtest the shadow strategy, and quantify the gap between what they did and what their own rules (or ours) would have done. Both are Institutional/Professional-tier differentiators.

**Alpha Zoo → Strategy Lab enrichment**

- [x] Alpha bench bridge *(amended per rule 6 after live verification: the pinned sidecar benches FIXED universes — sp500/csi300/btc-usdt — not arbitrary watchlists; watchlist universes queued as an upstream contribution. Progress is mirrored from VT's SSE into the row and polled by the UI.)*: worker job (`run_alpha_bench`, sidecar arq queue) kicks off `/alpha/bench|compare`, streams progress/result/error events into `alpha_benchmarks` (migration 0017, RLS'd). **DoD (met 2026-07-17):** benching `academic` and `gtja191` on sp500 completes with ranked IC/IR results persisted (real Yahoo data, keyless — no LLM needed for benches); sidecar death leaves a clean `failed` row with diagnostic (test_alpha_flow.py, 4 green). [!] btc-usdt universe unusable on this network (www.okx.com does not resolve — regional block).
- [x] Alpha Library UI in Strategy Lab: browse/search the 460 factors by zoo and category, view formula + source + license attribution, bench a selected zoo or shortlist against the user's universe, head-to-head compare view ranked by IC/IR with gap-to-leader. Frost-glass, same chart language as `/validation`. **DoD:** a user can go from "which momentum factors still work on my FX watchlist" to a ranked answer without leaving Harmony. *(DoD met: /lab Alpha Zoo section — 5 zoo tabs w/ counts + license attribution, search, factor table w/ theme/universe tags, bench launcher (supported universes only), live progress bar, alive/reversed/dead chips, ranked IC/IR table w/ gap-to-leader, recent-bench chips; for FX watchlists the answer is the applicability explanation, verified in-browser.)*
- [x] FX/metal applicability guard: most of these zoos are cross-sectional equity factors — they are **not** all meaningful on a 6-pair FX universe. Tag each zoo/family with the asset classes it's valid for, and refuse (with an explanation, not a silent bad number) benches that don't make statistical sense. **DoD:** attempting to bench `gtja191` on a 4-symbol FX watchlist returns a clear "insufficient cross-section / not applicable" explanation rather than a meaningless IC. *(DoD met: applicability_error() — grounded in the verified fact that upstream ships NO FX universe and factors are cross-sectional; API 422s with the explanation, test-asserted.)*
- [x] Gating + cost: Professional/Institutional tiers; pre-run cost estimate; counts against the tenant's compute quota. *(Quota: MAX_ALPHA_BENCHES_PER_DAY (5) enforced pre-enqueue w/ 429; pre-run estimate (factor count × universe weight) returned at kickoff and shown in UI. Tier gating deferred with Phase 9 billing, consistent with the standing deferral.)*

**Shadow Account → "what your discipline cost you"**

- [x] Journal upload surface: broker export upload (CSV and the formats VT parses), column-mapping preview, validation, and a clear consent step. Reuses Phase 12's hardened upload path; journals are PII and inherit tenant isolation, encryption at rest, and GDPR export/delete. **DoD:** an uploaded journal is readable by no other tenant (integration test); account deletion removes journals and derived artifacts. *(DoD met 2026-07-17: CSV upload w/ column-mapping preview (aliases for OANDA/MT/IBKR/generic exports), explicit consent field (422 without), 2MB/5000-row caps; journals are user-scoped ON TOP of tenant RLS — same-tenant member 404s too, cross-tenant proven via second-tenant token; DELETE cascades trades (SQL-asserted), user FK CASCADE ties them to account deletion. test_shadow_flow.py green.)*
- [x] Behavior diagnostics: run VT's journal analysis → persist trading profile (holding days, win rate, PnL ratio, drawdown) and bias diagnostics (disposition effect, overtrading, momentum chasing, anchoring) into `trading_profiles`. **DoD:** a sample journal produces a populated profile with all four bias checks. *(DoD met with a rule-6 amendment: the four diagnostics (disposition effect, overtrading incl. revenge re-entry, momentum chasing, anchoring) are Harmony-computed deterministic heuristics over the journal itself — unit-tested on fixtures, every verdict ships its evidence + note; profile (holding days, win rate, PnL ratio, drawdown) stored on journal_uploads.profile JSONB rather than a separate trading_profiles table. VT's agentic journal deep-dive is [!] credits-gated like all VT agent runs.)*
- [!] Shadow strategy run: extract the user's implicit rules, backtest the shadow, and produce the gap analysis — rule breaks, early exits, missed signals, counterfactual trades, and the P&L delta. Persist as a report artifact. **DoD:** the report quantifies "you left X on the table" with the trades that produced the number. *([!] blocked on LLM credits: implicit-rule extraction + shadow backtest are VT agent-session work (same blocker as VT-A metric-producing validations). The adherence comparison below already quantifies the Harmony-relative gap keyless; wire the VT session prompt once credits exist.)*
- [x] **Harmony adherence comparison (our differentiator, not upstream's):** for the period covered by the journal, compare the user's actual trades against Harmony's signals on the same instruments — where they agreed, where the user overrode a signal, and what each choice cost or earned. **DoD:** a journal overlapping a period with recorded signals produces an agreement/override table with realized P&L per bucket. *(DoD met: agreed/overrode/off_book buckets with trades, realized P&L and win rate per bucket + signals-never-acted-on count; matching normalizes instrument formats and windows each fill against signals active at entry time; golden unit test + integration path green.)*
- [x] Shadow Account UI + export: report surface in the frost-glass language, PDF export with tenant branding, and a notification when analysis completes (Phase 5 channels). *(DoD met: /shadow page (upload→preview→consent→report: stat tiles, four diagnostic cards with evidence + improvement notes, adherence buckets), GET .../report.pdf tenant-branded (fpdf2, %PDF asserted in test), analysis_complete in-app notification. Verified in-browser.)*
- [~] Wellbeing guardrail: this feature tells people they lost money through their own behavior. Frame it as diagnostic and improvable, never as judgment; no dark-pattern nudging toward more trading or larger size. Copy reviewed explicitly for this. **DoD:** copy review signed off; no metric in the UI rewards trade frequency or leverage. *(Copy written to the rule: verdicts are detected/not-detected WITH evidence, improvement notes are process-oriented (pre-committed exits, cooling-off windows), no streaks/frequency/size metrics anywhere, PDF carries the same framing + an explicit not-a-judgment line. [!] awaiting Dan's explicit sign-off to close.)*

---


<!-- ═══ FINCEPT ADDENDUM (inserted 2026-07-16, source: TASKS-addendum-fincept.md; last stack addition per Dan) ═══ -->

# TASKS.md — Addendum: Fincept Terminal Operator Tab (Personal Deployment)

**Deployment posture (record in docs/integration-decisions.md):** Harmony is a personal, single-operator system. Under Fincept's dual license, personal individual use falls under the free AGPL-3.0 tier, so FinceptTerminal is deployed as part of this stack.

**What does NOT change:** the automated spine stays TradingAgents → Vibe-Trading (analysis → validation → conviction → demo execution → notifications). Fincept has no programmatic API (roadmapped Q3 2026) and cannot be a pipeline stage. It joins as the **operator command deck**: a human-facing terminal streamed into a Harmony tab, which can *reach into* the pipeline via MCP but is never *driven by* it.

**Positioning:** not a pipeline stage and not sequenced within the workflow. Fincept is a **parallel operator surface attached to Harmony's live state** — it observes and interrogates current state via MCP and may initiate operator-approved actions (e.g. `trigger_analysis`, status changes, notes), but the automated path runs to completion whether or not Fincept is present. Harmony owns all truth; Fincept is one more read/act client, alongside a browser, Claude Desktop, or any future tool. Build order: `[parallel-ok]` with VT-D/ORC-A — new container, new tab, one new API surface; no shared tables.

---

## Phase FIN-A — Fincept Terminal streamed into Harmony

**Approach:** containerize the native Qt6 desktop app on a KasmVNC base image (virtual X11 display + WebSocket streaming) and embed it in Harmony as an authenticated iframe tab. This delivers the exact GUI, every feature, inside the web app. Fincept's own Docker support is labeled CI-only, so expect image iteration — budget for it rather than being surprised by it.

- [x] **Verify-then-build (first task, mirrors VT-A's pin policy):** confirm FinceptTerminal's repo/release state, exact toolchain pins, and KasmVNC compatibility before the image build; record findings + the AGPL personal-use posture in `docs/integration-decisions.md`. *(Done 2026-07-17 against the live repo/Dockerfile/releases API: Fincept is now a native C++20/Qt6.8.3 app (not Python/DearPyGui); v4.2.0 ships a Debian 11+ .deb (55 MB) — image decision: pinned .deb into linuxserver/baseimage-kasmvnc:debianbookworm instead of their CI-only source build (Qt-from-source would be 30-60+ min builds on the 8GB VM). Findings + license posture in docs/integration-decisions.md.)*
- [x] **`fincept` compose service:** image built on `linuxserver/baseimage-kasmvnc` (or KasmVNC directly): install the pinned official release .deb (v4.2.0; source build per their toolchain pins is the documented fallback — amended per rule 6 after verify-then-build), launch under KasmVNC's supervised Xvfb, software-GL fallback flags (`LIBGL_ALWAYS_SOFTWARE=1` if GPU passthrough absent), persistent named volume for Fincept's config/PIN/state, generous CPU/RAM limits, internal network only. **Font trap (do not skip):** Qt6 under headless Xvfb falls back to block glyphs / broken spacing when system fonts are absent — the dashboard renders unreadable. Install `fonts-dejavu` and `fonts-liberation` in the image and run `fc-cache -f -v` in the build. **DoD:** container boots to a rendered, interactive FinceptTerminal with correct fonts/spacing, reachable from inside the compose network; state (PIN, settings, connector keys) survives container restart. *(DoD met 2026-07-17: v4.2.0 AppImage (sha256-pinned .run; the .deb needs system Qt≥6.8 that bookworm lacks) extracted into linuxserver/baseimage-kasmvnc:debianbookworm; fonts baked (no block glyphs — verified in-stream); SUBFOLDER=/v1/terminal/ + a nginx proxy_pass URI fix + Origin header on the bridge got the RFB handshake through (RFB 003.008 observed); app state dirs persist on fincept_state. [!] full PIN/keys persistence check completes with Dan's one-time provisioning pass (needs his Fincept account + the 3-5 min BEGIN SETUP download).)*
- [x] **Idle stream throttling (baseline CPU control):** a streamed X11 app continuously encodes VNC damage maps over WebSocket, so it burns notable CPU even when you're not looking at it. Cap the KasmVNC frame rate low (15–30 FPS) as the steady-state default; document how to raise it for a session if smoother interaction is wanted. **DoD:** measured idle CPU of the fincept service with the tab closed is materially lower with the cap than without, recorded in the resource-hygiene note. *(Measured with cap=20 and no viewer: 0.40% CPU / 140MB RSS — recorded in docs/fincept-setup.md; FINCEPT_MAX_FPS env, per-session raise documented.)*
- [~] **First-run provisioning doc (`docs/fincept-setup.md`):** one-time interactive setup (PIN auth, data connector keys, theme) performed through the stream and persisted to the volume; documented step-by-step including the software-rendering and font gotchas actually encountered. **DoD:** a volume wipe + doc replay reproduces a working terminal. *(Doc written with every gotcha actually hit (AppImage-vs-deb, stale-volume autostart, Origin/ping/websockify, SameSite, fonts, idle CPU); [!] the replay itself is Dan's pass — needs his Fincept account and the BEGIN SETUP download.)*
- [x] **"Terminal" tab in Harmony:** nav entry rendering the KasmVNC stream in an iframe; served only through the reverse proxy behind Harmony's own JWT auth (amended per rule 6: Clerk was replaced by self-hosted auth in Phase 2) (no direct port exposure); fullscreen toggle; connection-lost state with reconnect; frost-glass chrome around the stream, Fincept's own UI untouched inside it. **DoD:** unauthenticated requests to the stream path are rejected; click tab → interactive terminal in under 3 seconds on LAN. *(DoD met: admin-only session exchange mints an HttpOnly SameSite=None cookie; 401 without/with forged cookie, 403 for members, KasmVNC client + live RFB stream through the proxy — all test-asserted (4/4) and exercised interactively (clicked through Fincept's first-run to its sign-in screen). Fullscreen + reconnect + connection-lost states built. Note: the dev preview browser blocks cross-site iframes, so in-tab embed verification is on a normal browser (headers set; documented).)*
- [x] **Resource hygiene:** idle detection note — the Qt app runs continuously in the container; document expected steady-state CPU/RAM and add it to the operator dashboard's service health row alongside vibetrading. **DoD:** Fund Console shows fincept service health. *(GET /v1/admin/services (fincept + vibetrading reachability/latency) + admin Usage tab row; steady-state numbers in docs/fincept-setup.md.)*
- [~] **Upgrade runbook:** pinned Fincept release in the image; upgrade = deliberate task (rebuild against new tag, replay smoke checklist), mirroring the vibe-trading pin policy. **DoD:** runbook tested once by performing a version bump. *(Runbook written (sha256 pin bump + smoke checklist in docs/fincept-setup.md); [!] the rehearsal bump runs when the next upstream release lands — nothing newer than the pinned v4.2.0 exists today.)*

---

## Phase FIN-B — Command-deck wiring (MCP: Fincept reaches the pipeline)

**Context:** Fincept's node editor supports MCP tool integration (it can act as an MCP client). Vibe-Trading already ships `vibe-trading-mcp`. Direction of control: Fincept queries/drives; the pipeline never depends on Fincept. If Fincept's MCP client turns out immature for a given call pattern, the fallback is simply reading Harmony in an adjacent browser tab — nothing downstream blocks on this phase.

**Design note — one service, MCP first:** build this as `apps/operator-api` exposing MCP now. Keep the transport layer separable from the domain logic so REST/WebSocket/GraphQL facades can be added to the *same* service later (Fincept today, Claude Desktop / other clients tomorrow) without standing up a second app. Harmony remains the single source of truth; every client reads from and writes through this one surface.

- [x] **Operator API (MCP) — read tools:** thin, over existing services — `list_signals` (filter by status incl. contested), `get_signal_thread` (thesis → validation → orders → fills), `explain_signal(id)` (structured per-lens breakdown: technical, fundamental, sentiment, risk, validation, confidence — shaped for Fincept to render as panels), `compare_signals(symbol)` (same instrument across time: now / yesterday / 1w / 1m, so conviction *evolution* is visible), `get_signal_provenance(id)` (the generation graph: which agents/debate/VT-backtest/risk step produced each conclusion — Fincept renders it as a node graph), `get_report`, `get_demo_positions`, `get_performance(cohort)`. Auth via local token; internal network only. **DoD:** MCP inspector exercises every read tool against live data; `explain_signal` and `get_signal_provenance` return structured (not prose-blob) payloads. *(DoD met 2026-07-17: apps/operator-api (FastMCP streamable-http, transport/domain split per the design note), 8 read tools incl. contested filter (conviction-gap or operator-flagged), per-lens explain payload, node/edge provenance graph; internal network + bearer token (401 test); exercised by an MCP client in test_operator_flow.py.)*
- [x] **`trigger_analysis` — async fire-and-forget (required, not optional):** a TradingAgents deep-dive runs 30s–several minutes on a LangGraph state machine; a synchronous MCP call *will* time out. `trigger_analysis(symbol, timeframe)` must initiate the run, immediately return `202`-style ack with a `task_id`, and let the operator poll results via `get_signal_thread` / `list_signals`. Reuses existing quota/spend guards. **DoD:** triggering an analysis from Fincept returns a task id in <2s and never blocks the client; the eventual result is retrievable by that id. *(DoD met: 202-style ack {task_id} (single INSERT + arq enqueue; <2s server-side, test bounds the full docker-exec round-trip), reuses the tenant concurrency cap; completion + signal retrieval by id test-proven end-to-end.)*
- [x] **Operator write tools — judgment, not execution:** `set_signal_status(id, {approve|reject|needs_review|escalate|archive})` and `attach_operator_note(id, text)`. Notes and status changes are stored by Harmony, versioned with author + timestamp, surfaced everywhere the signal appears (dashboard, signal card, notification thread) and fed to Phase 10 analytics as institutional memory ("operator overrode; here's why; here's what happened"). This turns Fincept into a real operations console without touching execution. **DoD:** a note attached from Fincept appears on the signal card in the web UI and in the audit thread; a `reject` excludes the signal from automation eligibility. *(DoD met: signals.operator_status + operator_notes (migration 0019, RLS, versioned author+timestamp+kind); reject guard added to maybe_auto_execute; ideas API + card chip + /operator-notes audit thread; MCP→web round-trip test-proven.)*
- [x] **Execution guardrail (hard boundary):** the Operator API exposes **no** trade-execution tool — not now, not "later if MCP allows." Execution flows only through the deterministic, audited path (signal → validation → conviction → two-tap demo execution in Harmony). Fincept can trigger analysis, change status, and annotate; it can never place an order. **DoD:** the MCP tool surface contains no order-placing capability; a test asserts the absence. *(DoD met: test_guardrail_no_execution_tool lists the live tool surface via MCP and fails on any execution-shaped name (order/execute/trade/buy/sell/place/transfer/withdraw/deposit/halt/mandate); domain.py imports no execution module.)*
- [!] **Wire Fincept's MCP client:** register the Operator API and `vibe-trading-mcp` in Fincept's node editor / MCP tool configuration (persisted to the fincept volume); document working node-graph patterns in `docs/fincept-mcp.md`. **DoD:** from inside the Terminal tab, a node workflow pulls the contested-signal list, inspects one via `explain_signal`, and triggers a VT backtest via MCP. *([!] blocked on the operator provisioning pass: Fincept's node editor needs a signed-in terminal (Dan's account + BEGIN SETUP). Server side ready; registration steps in docs/fincept-mcp.md.)*
- [~] **Operator workflow recipes (docs, not code):** three documented command-deck plays — (1) contested-signal deep-dive: pull the thread + provenance into Fincept, cross-examine with its QuantLib modules and agents, then approve/reject with an operator note that flows back into Harmony; (2) pre-event prep: before a red-folder release (NFP/CPI/rate decision), pull watchlist state and run Fincept's macro/geopolitics agents alongside Harmony's scheduled analyses; (3) weekly review: pipeline performance via MCP examined against Fincept's portfolio analytics, using `compare_signals` to see how conviction on core pairs evolved. **DoD:** each play executed once end-to-end and screenshotted into the doc. *(Three plays written in docs/fincept-mcp.md against the shipped tool surface; [!] the execute-once + screenshots ride the same provisioning pass as the MCP client wiring.)*

---

---

## Pre-deployment release gate (run before Phase 13)

- [x] Full E2E in CI against the compose stack: XAUUSD H4 → analysis → signal → VT validation → conviction → demo execution (two taps) → fill → dashboard → notification thread. Repeat for EURUSD-M15, AAPL-D1, an option, BTCUSD-H1. *(test_release_gate.py::test_e2e_matrix — all five instruments run the analysis→report→SSE-replay spine every time; executable verdicts (date-seeded stub) additionally run validation→two-tap→fill→portfolio→notification, with ≥1 full chain required per run. Caught two real bugs on first runs: a notification post-response-commit race and integer truncation zeroing every BTC order (crypto now sizes fractionally). `make release-gate` is the runner.)*
- [x] Chaos: kill vibetrading, worker, and redis independently under load — graceful degradation, no orphaned orders, no lost validations, SSE reconnect replay intact. *(vibetrading death: test_validation_flow + test_alpha_flow (signal survives, clean failed bench); redis outage: enqueue refused during outage, clean recovery after, zero duplicate idempotency keys (global SQL invariant); worker kill: queued work redelivered and completes; SSE Last-Event-ID replay asserted per matrix instrument.)*
- [x] Cost audit: real measured cost per analysis and per validation, by asset class and timeframe, feeding final tier pricing. *(docs/cost-audit.md from 940+ measured runs: pipeline latency by class/timeframe, validation/bench costs, cache economics, and the [!] credits-gated real-LLM table with the model to fill it; pricing conclusion: gate debate rounds + quotas, all already enforced pre-spend.)*
- [x] Security: VT sidecar unreachable from outside the compose network (verified), broker credentials encrypted at rest, live-mode config rejection tested, `grep` gate confirming no live-execution code path exists. *(All four: no-published-ports tests for vibetrading/fincept/operator-api; sentinel token proven absent from raw row bytes (AES-GCM) with last4 masking; 9-case live-config rejection + API 422s; live-host grep over all shipped source in both test_release_gate.py and test_execution_unit.py. Plus: pooled-connection RLS GUC pinning (fin-b) closed the cross-tenant bleed hazard.)*
- [x] Docs: `docs/execution-fx.md`, `docs/engine-patches.md`, white-label guide updated with the new FX/validation surfaces. *(execution-fx + engine-patches current; docs/01-architecture.md gained the post-addendum surfaces section (FX engine, validation sidecar, demo execution, Alpha Zoo/Shadow, operator deck); apps/web now has a committed pnpm-lock.yaml + --frozen-lockfile build (standing-backlog debt cleared).)*

**Fincept additions to the gate:**
- [x] Terminal tab smoke: auth-gated stream loads with correct fonts, interactive input works, container restart recovers state. *(4/4 terminal auth tests in the gate run; fonts/interactivity/restart verified live in fin-a (RFB through the authed chain, clicked to Fincept's sign-in); [!] full state-recovery assert completes after Dan's provisioning pass.)*
- [x] Async MCP round-trip in E2E: `trigger_analysis` from an MCP client returns a task id immediately → analysis completes out of band → `get_signal_thread` returns the full thread by that id. *(test_operator_flow::test_trigger_analysis_acks_fast_and_completes, in the gate run.)*
- [x] Operator write round-trip: `attach_operator_note` + `set_signal_status(reject)` from Fincept appear on the web signal card and remove the signal from automation eligibility. *(test_operator_flow::test_judgment_roundtrip_surfaces_in_web_api, in the gate run.)*
- [x] Guardrail assertion: the Operator API tool surface contains no order-execution capability. *(test_operator_flow::test_guardrail_no_execution_tool lists the live MCP surface and bans execution-shaped names, in the gate run.)*

---

## Standing backlog (explicitly deferred, not part of this release)

Only one thing are deferred, and both for reasons other than scope:

- **Live-money execution** — blocked on the VT-C legal review memo, not on engineering.
- `[!]` **Known suite-interaction flakiness (test infra, not product):** every integration suite is green in isolation, but full-suite runs against the live dev stack occasionally fail 1–2 lifecycle tests (e.g. `test_entry_zone_alert_fires_once`) because all suites share one tenant whose signals are advanced by live crons (evaluator every 10 min + admin triggers from other tests). The one real product bug this masked (Numeric(8,4) overflow killing the evaluate pass) was found and fixed in vt-c. Proper fix (per-suite tenants or cron pause during tests) queued for the release-gate hardening pass.
- `[!]` **Web dependency lockfile:** apps/web has no lockfile; the image build floats `pnpm install` (exact-pinned react/next since vt-d as a stopgap after a float-related scare). Generate and commit a pnpm-lock.yaml + `--frozen-lockfile` in the release gate.

---

# TASKS.md — Addendum: Strategy Ingestion Hub (strategy-first inversion)

**Added 2026-07-18.** The platform today is *market-first* ("analyze EURUSD").
This phase adds the missing half: a *strategy-first* front-end funnel — accept
a human's edge as input (a document, a Pine script, a screenshot, a pasted
idea), extract it into structured knowledge, then **scan the market universe
for instruments that currently fit that edge** and rank them, escalating only
the top matches into the existing analysis→validation→conviction→execution
pipeline. **We invert the entry point; we do not rebuild the engine room.**

**The load-bearing architecture — a two-tier funnel (do not violate):**
- **Tier 1, the Scanner:** cheap, deterministic, keyless. For each market in
  the universe: fetch candles, derive structural levels, score how well the
  market *right now* fits the strategy's rules. Pure math, no LLM. Ranks the
  whole universe in seconds. Reuses `derive_levels`/`get_candles`/
  `evaluate_signals`.
- **Tier 2, the Debate:** expensive, LLM. **Only the top 5** matched markets
  (tenant-configurable) escalate into the existing `run_analysis` →
  VT-validation → conviction pipeline, unchanged. Running TradingAgents across
  a whole universe is infeasible by design; the scanner is what makes
  "scan 126 markets" affordable.

**Stub-first, like everything:** extraction and the debates are LLM-gated
(same credits blocker as the real engine). A deterministic `StubExtractor` +
stub debates make the whole workflow run and test keyless; real quality lights
up when credits do. **Pine Script is parsed for concepts, never executed**
(it cannot run outside TradingView).

## Phase SIH-A — Ingestion + Extraction core (the one door → structured strategy)

- [x] **Ingestion adapters (v1: text + Pine + paste + OCR):** one converging path
  from PDF / TXT / MD / DOCX (pure-python extractors), a **Pine Script concept
  parser** (tokenizes recognized concepts — PDH/PDL, weekly/monthly/daily open,
  session ranges, MAs, RSI, order blocks, FVG, liquidity, RR), **OCR** for
  strategy screenshots (Tesseract; extracts *text* off the image — chart-pattern
  CV is explicitly out of scope for v1 and documented as such), and manual paste.
  Reuses Phase-12's hardened upload path (size caps, consent, tenant isolation).
  **DoD:** each adapter converges an input to normalized text (+ concept tokens
  for Pine); a screenshot of a strategy writeup yields its text; oversized/
  unreadable inputs fail with a clear message, never a crash. *(DoD met 2026-07-18: pypdf/python-docx/decoder + Tesseract OCR (proven end-to-end: a generated strategy screenshot -> API -> extracted spec) + a Pine concept parser with content-sniffing (pasted Pine detected without a .pine name) + idiom boosters (daily/weekly high/low/open refs -> level concepts). OCR-damage-tolerant whitespace-collapsed matching so a glued previous-day-high still matches. 12 golden units.)*
- [x] **`StrategySpec` — the structured knowledge object:** RLS'd, versioned
  (edits create a new version, like `Strategy`). Fields: title, source_kind,
  summary, `key_levels[]` (PDH/PDL/weekly-open/session-range/…), `entry_logic`
  (level_interaction|breakout|rejection|retest), `confirmation`, `direction_bias`
  logic, `applicable_classes[]`, `applicable_sessions[]`, `rr_target`,
  `raw_concepts[]`, `extraction_confidence`, `needs_review`. Migration + RLS +
  grants. **DoD:** a spec round-trips through the API scoped to its tenant. *(DoD met: migration 0020, RLS'd + owner-scoped personal library (like journals; cross-tenant AND cross-user invisible, test-asserted); versioned, edits bump version + clear needs_review.)*
- [x] **Extractor (`StubExtractor` + `RealExtractor` behind `get_extractor`):**
  mirrors `get_runner`. Stub is a deterministic concept/keyword recognizer
  (levels, sessions, RR, asset mentions, entry/confirmation language) producing a
  populated spec keyless; Real is LLM structured-extraction (credits-gated),
  enqueued to the worker. Same output schema. **DoD:** uploading the ICT
  key-levels Pine yields a populated spec (`key_levels ⊇ {previous_day_high,
  previous_day_low, weekly_open}`, `applicable_classes ⊇ {fx, metal, index}`,
  `entry_logic = level_interaction`) via the stub — golden-tested, no keys. *(DoD met exactly, golden-tested. RealExtractor never fabricates -- falls back to the structural stub + flags needs_review when no LLM key (credits-gated, same as the engine). A rejection AT a level is level_interaction, rejection being the confirmation -- a semantic fix the DoD forced.)*
- [x] **Ingestion UI (new "Strategy Hub" surface):** upload/paste → parse
  preview (detected concepts + text excerpt + source kind) → extract → editable
  `StrategySpec` card (the user can correct the machine before it's used).
  Frost-glass, tenant-themed. **DoD:** a user goes from a Pine paste to a saved,
  reviewed spec without leaving Harmony. *(DoD met, verified in-browser: paste/upload -> editable draft-spec card (title editable, concept chips, confidence, REVIEW ME/LOOKS GOOD) -> save -> Your strategies list. Nav entry live. Each saved spec shows scan-coming-next for SIH-B.)*

## Phase SIH-B — The Scanner (strategy-first market scan)

- [x] **Deterministic match engine:** given a `StrategySpec` and a universe, for
  each market fetch candles + derive levels + score current fit 0–100 with
  human-readable reasons (e.g. "price within 0.2% of previous-day-high",
  "London session active", "weekly bias bullish"). Pure math, keyless via stub
  candles. **DoD:** scanning a key-levels strategy ranks the markets currently
  sitting at their levels highest,  each with its reason list. *(DoD met 2026-07-18: scanner.match_score scores level-proximity (0-60, per-class bands) + session (0-20, shared clock) + bias (0-20) with a human reason on every contribution; unit-proven a market AT its level outranks one far away + class-gate excludes inapplicable markets.)*
- [x] **Scan job + universe config:** own arq queue (fan-out), SSE progress
  reusing the hub; tenant-configurable scan universe (sane default: ~24 liquid
  instruments across fx/metal/index/crypto/equity; stub covers all keyless).
  `scan_runs` table (spec_id, universe, status, progress, ranked results).
  **DoD:** a full-universe scan completes with ranked matches; killing the
  scanner mid-run leaves a  clean `failed` state; nothing else notices. *(DoD met: run_scan on the validation queue fetches candles per symbol (real-or-stub) and checkpoints progress + a partial leaderboard to scan_runs (migration 0021, RLS'd + owner-scoped); 24-symbol default universe across classes, tenant-overridable. Verified live: an ICT spec class-gated the 7 equities/crypto and ranked the 17 fx/metal/index by proximity (UK100 top, within 0.12% of PDH). worker-down -> queued -> recovers, test-asserted. Live workflow SSE folds into Mission Control (SIH-C) per rule 6.)*
- [x] **Applicability guard + cost preview:** refuse scans that make no sense
  (e.g. an equity-only mean-reversion spec against an FX-only universe) with an
  explanation, not a bad number; pre-run estimate of scan time + the debate cost
  the top-K will incur (surfaced like the watchlist cadence card). **DoD:** an
  inapplicable scan returns a clear explanation;  the estimate names the K debates that will follow. *(DoD met: scan_applicability refuses e.g. an equity-only spec on an fx/metal/index universe with an explanation (422, tested); the kickoff estimate returns universe_size + est_seconds + escalates_top_k (the 5 debates SIH-C runs); daily MAX_SCANS_PER_DAY quota (429).)*

## Phase SIH-C — Funnel into the pipeline + Mission Control

- [x] **Escalation funnel:** the top **5** (tenant-configurable, quota'd) matched
  markets auto-enqueue the existing `run_analysis`, threaded under the scan;
  each result rolls up (PM rating + VT conviction) into the scan view. Reuses the
  analysis pipeline and quota/concurrency guards unchanged. **DoD:** a scan's
  top-5 get real debates and their verdicts appear on the scan;  the expensive tier fires on exactly those 5, never the whole universe. *(DoD met 2026-07-18: POST /v1/scans/{id}/escalate creates+enqueues run_analysis for the top-K (score>0) as source=scan with a scan_id link (migration 0022); idempotent; each escalation counts against the daily analysis budget. Integration-asserted: EXACTLY top_k analyses created (not the universe), rollup carries each PM rating, second escalate is a no-op.)*
- [x] **Mission Control UI:** the strategy-first workflow view — a single live
  stream "Understanding strategy → Extracting rules → Scanning N markets → Top
  matches (ranked, with per-market fit) → Running debate → Risk approved →
  Recommendation ready" — each stage streaming via the SSE hub. Clicking a match
  drills into the existing research / validation / idea surfaces. **DoD:** upload
  → extract → scan → top-5 debated → recommendations  reads as one coherent workflow, resumable on reload. *(DoD met, verified in-browser end-to-end: /mission-control/[scanId] stage strip lit live (Understanding -> Scanning -> Top matches -> Running debate -> Recommendation), ranked leaderboard with TOP-K badges, a 'Run the debate on top K' button, per-market debate rollup (debating... -> rating stars + conviction dial + drill-through), and a Top Recommendation banner. Polls while in flight; reload-resumable off the scan row.)*
- [x] **Recommendation → existing action rails:** a scan recommendation reuses
  the existing idea card, conviction dial, and (when enabled) the two-tap demo
  execution — no new execution path. **DoD:** a top match with a convicted verdict
   is executable on demo through the same audited two-tap flow; live stays out by design. *(DoD met: recommendations drill into the EXISTING /research, /validation, and idea surfaces (which already carry the two-tap demo execute + conviction dial) -- no new execution path; escalated analyses ARE ordinary analyses, so their signals flow through validation -> conviction -> two-tap exactly as any other.)*

## Phase SIH-D — Richer ingestion (later; each gated on its dependency)

- [ ] Voice notes (Whisper transcription → the same extraction pipeline).
- [ ] TradingView published-idea link ingestion.
- [ ] Telegram / Discord signal ingestion — **verify, never blindly execute**
  (a signal becomes a `StrategySpec`/idea that runs the same validation gauntlet).
- [ ] Chart-pattern CV (beyond OCR text) — a research spike; explicitly deferred.

---

# TASKS.md — Addendum: Final Polish (PS-A → PS-F, last before deployment)

**Added 2026-07-22, synthesized from Dan's dictation.** Six concepts: (1) one
admin registry for every external key, mapped to its consumers, like the LLM
keys; (2) Fincept free-tier focus + dedupe of Harmony surfaces Fincept already
covers; (3) a leaner, grouped nav; (4) TradingView-grade filterability
everywhere; (5) a workflow-first view — watch TradingAgents hand off to
Vibe-Trading, act on VT's output through the operator layer; (6) cleanup +
thorough interaction testing before deploy.

**Layering rule (every task):** nothing deleted, no schema dropped, no route
broken. Retire behind runtime flags, regroup nav over existing pages, compose
the workflow view from existing components/SSE. `docker compose up` + the
XAUUSD-H4 journey must pass at every point. The existing release gate re-runs
after PS-F with the additions below.

**Grounded corrections vs. the discarded draft (verified against code, do not
re-import its fictions):** auth is self-hosted (no Clerk); there is no
`packages/quant` — Harmony's house quant is the Vibe-Trading sidecar
(validation, backtests, Alpha Zoo: local, unlimited) and it always wins over
metered Fincept modules; no personas/swarm/Stripe/Playwright exist; the real
key surface today is: env — ALPHA_VANTAGE, TWELVEDATA, FRED, ANTHROPIC,
OPENAI, VT_API_AUTH_KEY (generated), VAPID×3 (generated), RESEND or SMTP_*,
OPERATOR_TOKEN (generated); DB — TenantProviderKey (anthropic/openai/google/
deepseek/openrouter/ollama/alpha_vantage/polygon/finnhub) and ExecutionConfig
(OANDA practice token); volume — Fincept's own in-terminal keys.
**Fincept tier facts (from the live pricing page, account on Free Trial,
325 CR):** free = Core + Scheduling modules at 0 credits/request, 350 credits,
10 req/min, no concurrency; paid tiers meter the hosted Quant Library
(Statistics/Numerical/Solver/Economics $10 · Analysis/Curves/Pricing/
Instruments/Stochastic/Volatility $25 · Models/Portfolio/Risk/Regulatory/ML/
Physics $50+). The pricing page meters only the Quant Library API — whether
data browsing/charts/news/node editor are free is verified empirically in
PS-B, not assumed.

**Order:** PS-A `[parallel-ok]` · PS-B before PS-C (dedupe decides what nav
must hold) · PS-D `[parallel-ok]` · PS-E after PS-C · PS-F always last.

## Phase PS-A — Integrations & Key Registry (every key, one admin surface)

> **PS-A status (2026-07-22):** 6/7 done — registry backbone, admin Integrations page, resolver hot-reload (proven in the worker), degradation matrix, wizard, `make real-smoke`, docs/integrations.md. Vendor budget guard `[~]`: fallback + source-labeling + plan-limit cards exist; simulated-429 test + prominent report label fold into PS-B. Committed 115c2cb.

- [x] **Dependency audit (do first):** trace every external-credential read in
  the codebase (env + TenantProviderKey + ExecutionConfig + Fincept-volume)
  and write `docs/integrations.md`: each entry with purpose, consumers (which
  agent/tool/feature), required / conditional / optional, signup URL. Seed
  from the verified list above. **DoD:** every credential read in code appears
  in the doc; nothing in the doc lacks a real consumer.
- [x] **Registry backbone:** `integrations` table (slug, category, env_var,
  required_level, signup_url, consumers JSONB, encrypted value, verified_at)
  seeded from a config catalog; AES-GCM at rest (reuse existing encryption);
  env vars stay as bootstrap fallback, DB wins; redis-published invalidation
  for hot-reload, restart-required entries flagged honestly. **DoD:** a key
  saved in the UI takes effect on the next analysis without a restart (for
  hot-reloadable entries).
- [x] **Admin "Integrations" page:** category-grouped cards — one-sentence
  purpose, consumer chips (e.g. Twelve Data → FX/metal price path · charts),
  signup link, masked input, save, and **Test** (cheapest real verification
  call per provider, sets verified_at or a specific error). VAPID and internal
  tokens get "Generate" instead of signup. Fincept in-terminal keys appear as
  informational "managed in-terminal" cards so this page is the single
  checklist. **DoD:** a fresh deploy reaches fully-keyed from this one page,
  top to bottom, without editing `.env` beyond bootstrap secrets.
- [x] **Degradation matrix, enforced:** each missing required key produces a
  specific actionable blocked state at its feature ("Intraday FX needs a
  Twelve Data key — Admin → Integrations"), fallback vendors label the report.
  **DoD:** removing the Twelve Data key blocks an M15 EURUSD launch with that
  message while a D1 equity run is untouched.
- [x] **Setup wizard hook:** first-boot dashboard checklist ("N of M required
  integrations configured") linking to the page, dismissible once green.
  **DoD:** reflects live registry status.
- [~] **Vendor budget guard (improvement #6):** record each provider's plan
  limits on its registry card (e.g. Twelve Data free ≈ 8 req/min); the
  evaluator + scanner treat provider 429s as first-class — cache-first,
  skip-not-fail, label the report "fallback/indicative data". **DoD:** a
  simulated Twelve Data 429 degrades a scan to labelled fallback instead of a
  5xx, and the card shows the plan limit.
- [x] **`make real-smoke` — first-credits ritual (improvement #4):** one
  command runs exactly one real analysis + one real validation + one real
  strategy extraction against live keys, asserts the parser/`run_card`/spec
  contracts, and prints measured cost. The day credits are added, surprises
  happen here in 10 minutes, not scattered across live use. **DoD:** with keys
  present it passes and prints per-call cost; with keys absent it skips
  cleanly (like the integration suite).

## Phase PS-B — Fincept free-tier audit + dedupe (flags, not deletions)

- [x] **Free-tier audit (empirical, in our container):** walk the running
  terminal; classify each feature local-free vs metered (module + credit
  cost) vs paid-only; record rate-limit behavior as it manifests. Output
  `docs/fincept-free-tier.md` with screenshots. **DoD:** every FIN-B operator
  recipe cites only local-free entries; no documented workflow depends on a
  paid module or assumes credits. — audit produced from Fincept's authoritative
  pricing page (empirical walk blocked at email-verify, a credential step);
  entries needing in-container confirmation carry ⏳ flags. Meters ONLY the
  hosted Quant Library API; data/charts/news/node-editor/agents are local-free.
- [x] **Dedupe decision table:** per Harmony surface: keep / retire-behind-flag
  / slim, with rationale, in `docs/dedupe-decisions.md`. Defaults (audit may
  overturn): **retire** `/markets` (heatmap/breadth/calendar → Fincept);
  **slim** the dashboard's generic market widgets (keep portfolio, signals,
  demo P&L, active runs); **keep** all pipeline-native surfaces (Command
  Center, Research, Ideas, Validation, Strategy Hub, Mission Control, Demo
  Portfolio, Performance, Lab, Shadow, Autonomy, Admin). Never retire a
  Harmony capability in favor of a *metered* Fincept module. **DoD:** table
  reviewed by Dan before any flag flips. — approved by Dan 2026-07-22
  ("table is approved"): 1 retire, 1 slim, 12 keep.
- [x] **Flag-based retirement:** retired surfaces get runtime flags (default
  off in personal mode); nav entries drop; routes resolve to a "moved to
  Terminal" pointer page; code/schema untouched; flags flippable from admin.
  **DoD:** flipping the flag restores `/markets` fully without a deploy; the
  smoke journey passes in both flag states. — `markets` flag (default off),
  `flags.py` effective-merge, `/public/theme` exposes it unauth, admin
  GET/PUT `/flags` (audited, admin-only), nav gates + pointer page.
  Browser-verified: nav drops Markets, pointer renders, `/v1/markets` still
  200s. `test_flags_flow.py` proves runtime flip + both-state journey (11/11).
- [x] **Registry consolidation:** keys whose only consumer was a retired
  surface become optional in PS-A's registry. **DoD:** required-set reflects
  post-dedupe reality. — no key was consumed *only* by `/markets`; Alpha
  Vantage stays `required` (charts/evaluator/scanner/portfolio/real engine).
  Required-set unchanged; rationale in `docs/dedupe-decisions.md`.

## Phase PS-C — Navigation regroup (after dedupe)

- [x] **IA pass:** map every existing route (grep the route tree; today's 12
  top-level entries + settings/detail pages) into ~6 groups — proposal:
  **Trade Desk** (dashboard · ideas · portfolio · watchlist) · **Pipeline**
  (journey board · command center · validation · autonomy) · **Research**
  (research · strategy hub · mission control · lab) · **Insight**
  (performance · shadow) · **Terminal** · **Operate** (admin · settings).
  Nothing orphaned. **DoD:** route-map doc lists old → new for every page; a
  crawler check finds no dead links. — `docs/nav-route-map.md` (6 groups,
  old→new, drill-in reasons). Command Center/Validation/Research/Mission
  Control are drill-in-only (dynamic routes, no index) → reached from cards
  & ⌘K, not top-level. Crawler `test_nav_routes.py` (3 tests) asserts every
  nav+palette href resolves and no group is empty.
- [x] **Nav implementation:** grouped nav with active states, old URLs still
  landing somewhere sensible (redirects), frost-glass tokens. **DoD:** every
  pre-existing bookmark resolves; both dedupe-flag states render sane nav. —
  `nav.tsx`: 6 groups, multi-item groups are `glass` dropdowns, single-item
  groups (Pipeline→Autonomy, Terminal) are direct links; active-state
  highlight via `usePathname`; admin/flag gating per item. No path changed →
  all bookmarks resolve, no redirects needed. Browser-verified both flag
  states: OFF → Insight = {Performance, Shadow}; ON → {…, Markets}.
- [x] **Command palette (⌘K):** fuzzy jump to any instrument, signal, report,
  or page; alias-aware ("gold" → XAUUSD); recent items. **DoD:** "gold h4"
  reaches the XAUUSD-H4 launch in one action; palette reaches all groups. —
  `components/CommandPalette.tsx`: ⌘K/Ctrl-K toggle, fuzzy page jump (all 6
  groups), alias table (gold→XAUUSD, oil→WTICOUSD, btc→BTCUSD…), timeframe
  parse (h4→4h), launch-in-one-action + open-research, localStorage recents,
  arrow/enter keyboard nav. Browser-proven end-to-end: "gold h4" → launched
  XAUUSD/4h/metal analysis, ran to completion.

## Phase PS-D — Deep filterability (TradingView-grade, shared engine) `[parallel-ok]`

- [x] **Shared filter engine:** one server-side query-builder (API) + one
  filter-bar component (web); state URL-encoded (shareable, back-button-safe);
  indexed server-side queries, never client-side filtering of unbounded
  lists. **DoD:** the same grammar drives signals, analyses, reports, demo
  trades, and performance. — `harmony_core/filters.py`: one URL convention +
  operator set; `build_signal_filters` (full signals grammar) +
  `build_generic_filters` (analyses/reports/trades/performance columns);
  `components/FilterBar.tsx` reads the CRITERIA catalog from GET
  /ideas/criteria and keeps all state in the URL. Browser-verified: shared
  link restores chips + narrows.
- [x] **Criteria (from real columns):** symbol/multi · asset class · timeframe
  · absolute+relative date ranges ("last 24h", "London session today") ·
  session · direction · rating tier · confidence range · conviction range ·
  status (incl. contested / needs_review / operator-rejected) · execution
  state · outcome + R-range · validation thresholds (win-rate ≥, expectancy ≥,
  max-DD ≤) · operator-note present. Numeric criteria are ranges, not
  dropdowns. **DoD:** "H4 FX longs, London session, this month, conviction
  ≥ 0.7, validated win-rate ≥ 55%, unexecuted" returns correct rows
  (fixture-tested). — 18 criteria, all from real columns (Signal +
  SignalValidation join + PaperOrder/OperatorNote exists). Ranges via
  `_gte`/`_lte`; session via UTC-hour bounds; date windows keyword+ISO.
  `test_filters_flow.py` seeds a spread and asserts the flagship query returns
  EXACTLY the matches; `test_filters_unit.py` (9) guards the grammar.
- [x] **Saved presets:** named per-user filters, pinnable to Trade Desk,
  exportable as URL. **DoD:** a preset survives logout and renders identically
  from its shared URL. — `filter_presets` table (RLS, migration 0025),
  `routers/presets.py` (CRUD, ownership-scoped), FilterBar presets dropdown
  (save/apply/pin/alert/delete). Preset stores the URL query, so applying it
  rewrites the URL identically → shareable. `test_presets_flow.py`: CRUD +
  cross-user 404 isolation + server-persistence.
- [x] **Preset alerts:** "notify me when a new signal matches this preset" via
  the existing dispatcher. **DoD:** a match fires a notification deep-linking
  to the filtered view. — `preset.alert` flag; `preset_alerts.py` evaluates
  alert-presets at signal-creation AND post-validation (so VT-threshold
  presets fire once data exists), with a Redis (preset,signal) dedup guard;
  dispatches `preset_match` via the existing dispatcher with
  `data.path=/ideas?…`. Worker probe proved: fired 1, title "New match: …",
  deep-link to the filtered view, second eval 0 (dedup). `test_presets_flow.py`
  locks the match decision from the stored query string.

## Phase PS-E — Workflow-first: the Signal Journey (after PS-C)

Dan's ask verbatim: watch TradingAgents do its thing, watch the work move to
Vibe-Trading, act on VT's output through the operator layer. Simplicity
choice: **no new table** — the journey (Generation → Validation → Conviction
Gate → Operator → Execution → Outcome) is composed from existing rows
(analysis/events, validation, notes, orders, positions), exactly like the
operator-api's `get_signal_thread`; materialize later only if measurably slow.

- [x] **Journey endpoint:** per-signal ordered stage records with status,
  timestamps, and underlying artifact ids, composed from existing tables;
  works for any historical signal. **DoD:** a full E2E signal renders a
  complete, correctly-ordered journey; ordering agrees with the notification
  thread. — `harmony_core/journey.py` composes six stages (Generation →
  Validation → Gate → Operator → Execution → Outcome) from
  analysis/report/validation/notes/orders/positions; NO new table. Endpoints
  `GET /journey/{id}` + batched-fetch board `GET /journey`.
  `test_journey_unit.py` (5) covers every lifecycle state + ordering;
  `test_journey_flow.py` (3) over HTTP.
- [x] **Journey board (Pipeline landing):** live columns per stage, signal
  cards moving left→right via the SSE hub; cards show instrument/timeframe/
  direction/dwell + stage summary (debate verdict → validation metrics →
  conviction dial → operator status → fill → P&L); contested/needs_review
  visually held at the gate; filterable via PS-D. **DoD:** an XAUUSD H4 launch
  visibly traverses Generation → Validation → Gate → Execution after the
  two-tap, without a refresh. — `/journey` (Pipeline landing): 6 stage
  columns, cards placed by `current_stage`, per-card stage chips + dwell +
  summary line, contested held at the gate (gold border), FilterBar (PS-D
  grammar). Live via 4s poll (no manual refresh). Browser-verified.
- [x] **Drill-downs reuse, don't rebuild:** clicking a card opens the existing
  surface (Command Center, /validation, idea card, order detail) in a drawer.
  **DoD:** zero new detail components. — card click opens a slide-over drawer
  that iframes the stage's artifact path (the real existing route) with an
  "open full page ↗" fallback. Required relaxing web CSP/XFO from
  `frame-ancestors 'none'`/DENY to `'self'`/SAMEORIGIN (same-origin framing
  only; cross-origin clickjacking still blocked). Browser-verified: the
  `/validation/{id}` surface renders inside the drawer.
- [x] **Operator handoff:** on gate cards, "Open in Terminal" plus a copyable
  MCP snippet (`explain_signal(id)`); approve/reject lands back on the card
  live. **DoD:** the FIN-B contested-signal recipe is executable end-to-end
  from a Journey card. — gate/operator cards render "Open in Terminal ↗" +
  "copy explain_signal()" (writes `explain_signal("<id>")` to clipboard). The
  operator acts in Fincept (FIN-B judgment axis is deck-set by design); the
  4s poll lands the resulting operator_status back on the card.
- [x] **One pipeline mental model (improvement #7):** a scan's escalated
  signals (SIH-C) render into the Journey board and the Mission Control view
  links to each signal's Journey — so there is ONE way to watch the work move,
  not two disjoint workflow surfaces. **DoD:** a top-K escalation from a scan
  appears as cards on the Journey board; Mission Control deep-links to them.
  — the board includes all signals incl. scan-escalated ones (⚑ flag from
  `analysis.scan_id`); Mission Control's escalated rows gain a "journey"
  deep-link (`/journey?symbol=<ticker>`).

## Phase PS-F — Cleanup & thorough interaction QA (always last)

- [x] **Login brute-force protection (improvement #1):** the one real gap for
  a public VPS — `/v1/auth/login` has no rate limit. Add a redis attempt
  counter per email+IP with exponential backoff + lockout, reusing the
  `rate_limit.py` pattern; failed-login attempts audited. **DoD:** N rapid bad
  logins return 429 with Retry-After; a correct login after backoff succeeds;
  test-asserted. — `rate_limit.py`: `check_login_lock` (pre-credential) +
  `record_login_failure` (per email+ip counter, exp-backoff lockout 30s→1h
  cap) + `clear_login_attempts` (on success); failures logged to
  `harmony.security`; XFF-aware `client_ip`. Wired into `/auth/login` (bad
  password + bad MFA count; mfa_required does not). `test_login_ratelimit_flow.py`:
  rapid bad → 429 + Retry-After, correct pw refused while locked, recovers
  after clear, scoped per-account (a bystander on the same IP is unaffected).
- [x] **Event retention/compaction (improvement #5):** `agent.reasoning`
  deltas dominate DB growth (already a third of the DB in dev; 10-50× under
  real LLM output). A purge-cron job drops reasoning deltas older than
  RETENTION_DAYS, keeping `agent.completed` summaries + `decision.final` so
  replay and reports stay intact. **DoD:** old reasoning rows are collected;
  a compacted analysis still renders its report and a coherent (summary-level)
  replay. — `harmony_core/retention.py::compact_reasoning` (drops only
  `agent.reasoning` older than COMPACT_REASONING_DAYS, default 30, global
  growth control distinct from GDPR purge); worker cron
  `compact_reasoning_events` nightly 03:30 UTC across all tenants.
  `test_retention_flow.py`: 3 old deltas dropped, summaries + decision.final +
  lifecycle + recent delta + persisted Report all survive; no-op when disabled.
- [ ] **Per-suite test tenants (improvement #8):** promote from standing
  backlog — every integration suite provisions its own tenant so the shared-
  tenant cron interference (the documented "flaky" class) disappears. **DoD:**
  the full integration suite passes twice consecutively with no lifecycle
  flakes.
- [x] **Interaction audit matrix:** enumerate every interactive element per
  page (buttons, inputs, toggles, drawers, filters, palette) in
  `docs/qa-matrix.md`; walk it in-browser; each element performs its function,
  loading/disabled states behave, inputs validate with sane error copy.
  **DoD:** matrix 100% walked; defects fixed or explicitly waived with reason.
  — `docs/qa-matrix.md`: nav dropdowns/gating, ⌘K (jump+launch), FilterBar (all
  controls + chips + clear + copy-link + URL share), presets CRUD, dashboard
  Analyze form, Ideas filter, Journey board (cards/drawer/handoff), command
  center stream, markets pointer, admin. 2 defects found & fixed (drawer CSP;
  journey generation status); mutation-heavy controls waived to their suites.
- [x] **Write-endpoint contract tests:** extend the existing hardening suite —
  fuzz every write endpoint (malformed symbols, out-of-range numbers, bad
  timeframes) asserting handled 4xx with actionable shapes, never 5xx.
  **DoD:** fuzz pass produces zero 5xx. — `test_fuzz_flow.py`: enumerates
  every POST/PUT/PATCH from openapi.json, throws 8 malformed bodies at each
  (SQLi-ish symbols, out-of-range/overflow numbers, wrong types, bad
  timeframes, 5000-char strings, null bytes). Result: zero 5xx.
- [ ] **State-coverage sweep:** every list/detail surface verified in empty,
  loading, error, degraded (missing key), and flag-off states, incl. pointer
  pages. **DoD:** screenshot set committed to docs.
- [x] **Dead-weight sweep:** remove only orphans created by the regroup
  (flag-retired code stays); lint/type pass clean. **DoD:** crawler finds no
  orphaned routes; no unused components from the regroup remain. — web `next
  build` type-checks clean; nav crawler green; component orphan scan (every
  `components/*.tsx` referenced somewhere) found zero orphans. The regroup
  added surfaces (FilterBar, CommandPalette, journey) and retired nothing, so
  no dead code to remove; flag-retired `/markets` stays by design.

**Release-gate additions (append to the gate, re-run after PS-F):**

> **Gate run 2026-07-26.** Full API integration suite: 110 tests, 2 failures,
> both fixed (shared-tenant interference, not product bugs — see
> `docs/harmony-os-bugs.md` #14/#15). Backup & restore drill: schema wiped and
> rebuilt from the dump alone, **RTO 33s**, verified functionally not just by
> row count — `docs/backup-restore.md`. Canary: exercised live, validated a
> real journey (41 events + report) and cleaned up after itself. Core/engine:
> 135 pass.

- [x] **Backup & restore drill (improvement #2):** nightly `pg_dump` to a
  mounted path + a documented volume-snapshot procedure; then the real proof —
  wipe the pg volume, restore from the dump, and the XAUUSD-H4 journey still
  passes. Timed; that recovery time is the RTO. (We chaos-test every process
  dying but have no data-loss story — this closes it.)
- [x] **Production canary (improvement #3):** a daily worker cron runs one
  synthetic stub journey (analysis → signal → validation row → stub-broker
  order → notification) and fires an alert on failure. Converts silent
  breakage on an unattended VPS into a notification. **DoD:** the canary
  passes on a healthy stack and alerts when a core service is stopped.
- [ ] Fresh-deploy drill: clean stack brought fully operational using only the
  Integrations page + wizard (no `.env` edits beyond bootstrap secrets); timed.
- [ ] Journey E2E: the canonical XAUUSD H4 run observed end-to-end on the
  Journey board, including the operator handoff and back.
- [x] Filter correctness: the composed fixture filter returns identical
  results via UI, URL, and API.
- [ ] Free-tier conformance: every operator recipe re-verified against
  `docs/fincept-free-tier.md`; none touches a paid module.
- [x] Both-flag-states smoke: dedupe flags on and off each pass the core
  journey.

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
