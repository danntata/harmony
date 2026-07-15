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

- [ ] **Asset-class detector** in the engine wrapper: classify every inbound symbol as `fx | metal | crypto | equity | index | option`. Persist `asset_class` on `analyses`, `signals`, and `reports`. **DoD:** unit tests classify EURUSD, USDJPY, GBPJPY, XAUUSD, XAGUSD, AAPL, 0700.HK, BTCUSD, SPX500, and an option symbol correctly.
- [ ] **Precision fix (breaks FX today):** per-class decimal handling in the price path — 5dp FX majors, 3dp JPY crosses, 2dp XAU/equities, dynamic for crypto. Remove the blanket `.round(2)` in the fetch path via our wrapper (document the patch strategy in `docs/engine-patches.md`). **DoD:** an EURUSD market report shows 1.08523, not 1.09; regression test fails loudly if 2dp rounding ever returns.
- [ ] **Spot gold, properly.** Do not ship XAUUSD priced off `GC=F`. Route XAU/USD (and XAG/USD) to a genuine spot feed (Twelve Data `XAU/USD` or OANDA); keep the futures symbol available only as an explicit, labeled fallback that the report states clearly. **DoD:** an XAUUSD H4 analysis prices within normal spread of a broker spot quote; if the spot feed is unavailable, the report explicitly says it used a futures proxy.
- [ ] **Per-class analyst profiles:** fx/metal/index → `selected_analysts=("market","news","social")`; equity → all four (fundamentals intact); crypto → market+news+social; option → underlying's profile + options context. Profiles configurable per tenant. **DoD:** an EURUSD run never invokes the Fundamentals Analyst; an AAPL run still does, unchanged.
- [ ] **Per-class benchmarks:** FX → DXY or raw return (not "alpha vs SPY"); metals → raw return; crypto → BTC-USD; equity → existing suffix map. Wire through `benchmark_ticker`. **DoD:** an XAUUSD decision-log reflection contains no SPY reference.
- [ ] **FX/macro context:** extend `global_news_queries` per class — FX adds rate differentials, CPI/NFP/PMI prints, and central-bank speakers for the pair's two currencies; XAU adds real yields, DXY, and safe-haven flow. Wire the FRED vendor (`FRED_API_KEY`) into compose. **DoD:** a EURUSD run's news report contains both ECB and Fed policy coverage; an XAUUSD run references real yields or DXY.
- [ ] **Options support:** options analyses attach chain context (IV, open interest, expiry) to the underlying's analysis and constrain the Trader's proposal to option-expressible structures. Data via the existing vendor abstraction. **DoD:** an option analysis produces a decision referencing strike/expiry, not just a directional call on the underlying.
- [ ] **Pip/point arithmetic module:** shared `packages/core` utilities — pip value, pip distance, lot sizing, R-multiple — per instrument class. Every SL/TP/sizing number in the system flows through it. **DoD:** unit tests for EURUSD (0.0001), USDJPY (0.01), XAUUSD (0.01/point), plus lot-size math against a known-good table.
- [ ] **UI:** pair-aware input (accepts EURUSD/XAUUSD as typed), asset-class badge, per-class precision rendering everywhere prices appear (reports, watchlist, dashboard, signal cards), pip-denominated stop/target display for FX and metals. **DoD:** a mixed watchlist (AAPL, EURUSD, XAUUSD, BTCUSD) renders each at correct precision.
- [ ] **Disclaimer update:** FX and leverage risk language added to the standing research-not-advice disclaimer on all FX/metal surfaces.

---

## Phase FX-B — Full FX timeframe support (H4 flagship, M15 floor)

**Context:** the framework fetches daily bars only. A full agent run takes minutes, so sub-M15 is out of scope by physics, not preference — H4 is the sweet spot (6 candles/day, analysis latency is noise against the bar). yfinance serves 1h natively (~730d) and 15m (~60d); H4 is resampled from 1h. Yahoo FX is indicative spot with no volume/spread — acceptable for H4, insufficient below it, hence the real FX provider task.

- [ ] **Interval-aware data path:** thread `interval` (`15m|1h|4h|1d`) through the price and indicator fetch in the engine wrapper; H4 resampled from 1h with correct OHLC aggregation and configurable broker-time candle alignment. **DoD:** EURUSD H4 indicator values (RSI/MACD) match a TradingView reference for a spot-check week within tolerance.
- [ ] **As-of semantics:** `run_analysis(symbol, as_of: datetime, timeframe)` replaces date-only; analysis anchors to the **last closed candle**, never a forming one. Schema: `timeframe`, `as_of_at` on analyses/signals. Equity daily flow collapses to today's behavior unchanged. **DoD:** two H4 runs 4h apart on the same day produce distinct analyses with distinct candle anchors; no run ever reads a partial bar.
- [ ] **Timeframe-scaled context:** per-timeframe config for news lookback (H4: 24–48h; M15: ~6h; D1: 7d), indicator bar windows, and debate rounds (intraday defaults to 1 for latency/cost). **DoD:** an H4 run's news report contains no article older than the configured window.
- [ ] **Timeframe-aware reflection:** the self-learning loop grades decisions over the next N bars of *their own* timeframe (H4 → next 6 bars ≈ 24h), stored with horizon metadata. **DoD:** decisions table carries horizon; backfill computes bar-based outcomes for FX decisions.
- [ ] **Real FX data provider:** add Twelve Data (or OANDA/Polygon forex) to the vendor chain as ordered fallback `"twelvedata,yfinance"` for FX/metal intraday; surface spread/quote metadata where available; this same provider serves the spot-gold requirement from FX-A. **DoD:** with the key set, an M15 EURUSD run sources bars from the provider; without it, falls back and the report flags "indicative data".
- [ ] **Candle-close scheduler:** arq cron per (watchlist item, timeframe) firing at candle close in broker time, respecting the 24/5 session calendar and weekend gap, tenant spend caps, and concurrency limits. **DoD:** a watchlisted EURUSD-H4 item produces exactly 6 analyses per trading day and none over the weekend.
- [ ] **Session awareness in UI:** session clock strip (Sydney/Tokyo/London/NY, active highlighted), timeframe selector (M15/H1/H4/D1) on launcher and ticker pages, Lightweight Charts rendering the selected interval, Command Center header showing candle anchor + timeframe. **DoD:** H4 vs D1 on the same pair visibly differs in chart granularity and report content.
- [ ] **Cadence cost guardrail:** when watchlisting an intraday pair, show estimated cost/day (runs × per-run cost) before confirming; enforce the tenant spend cap pre-enqueue. **DoD:** a tenant at cap gets a clear blocked state, not a silent failure.

---

## Phase VT-A — Vibe-Trading validation bridge (every signal gets a second opinion)

**Context:** Vibe-Trading (HKUDS, **MIT** — no licensing friction) ships multi-market backtest engines including a dedicated **Forex engine**, with Monte Carlo, Bootstrap CI, Walk-Forward validation, and post-backtest attribution; every run emits a machine-readable `run_card.json`. It exposes REST+SSE (`vibe-trading serve`) and MCP, and is Dockerized. It runs as an internal sidecar: Harmony's API stays the only tenant-aware public surface.

- [ ] **`vibetrading` compose service:** built from a **hard-pinned** `vibe-trading-ai` version (they release near-weekly with API-touching changes — pin it, and treat upgrades as deliberate tasks), `API_AUTH_KEY` set, named volume for sessions/artifacts, `/health` healthcheck, internal network only. **DoD:** worker container reaches it; host cannot.
- [ ] **Signal → backtest translator:** deterministic mapping from a Harmony signal (symbol, asset class, timeframe, direction, entry zone, SL, TP, sizing) to a VT backtest config — correct engine per class (Forex engine for FX/XAU), symbol-format translation from our normalization to VT's loader conventions, timeframe mapping. **DoD:** golden tests for XAUUSD-H4, EURUSD-H4, EURUSD-M15, AAPL-D1, BTCUSD-H1.
- [ ] **Validation job:** on `signal.created`, enqueue `validate_signal` on its own low-priority arq queue (separate concurrency cap + timeout); POST to VT, stream/poll the run, parse `run_card.json` + validation + attribution into `signal_validations` (win_rate, expectancy, max_dd, mc_confidence, walk_forward, benchmark_excess, raw artifacts JSONB, vt_run_id). **DoD:** kill the VT container mid-validation → the signal survives with `validation_unavailable`; on restart, retry succeeds. Nothing else in the platform notices.
- [ ] **Composite conviction score:** versioned, configurable blend of Harmony's debate-derived confidence and VT's empirical score (from win rate, MC confidence, drawdown). Store both components separately, never overwrite the signal's own fields. **DoD:** score is reproducible from stored components; a formula version change only affects new rows.
- [ ] **Graphical VT surface inside Harmony (`/validation`):** this is a first-class product surface, not a JSON dump — equity curve of the backtested setup, drawdown profile, R-multiple distribution, Monte Carlo cone, walk-forward windows, trade-level attribution table, regime breakdown. Frost-glass tokens, tenant-themed, same chart language as the rest of the app. Pending/failed/unavailable states designed. **DoD:** a user can read the full quant verdict without ever seeing Vibe-Trading's own UI.
- [ ] **Signal card integration:** "AI Fund verdict" vs "Quant desk validation" side by side, composite conviction dial, drill-through to `/validation`. Backtest-≠-future-results disclaimer attached.
- [ ] **Validation cache (cost control, not a nice-to-have):** cache key = (symbol, timeframe, direction, normalized entry/SL/TP geometry, engine version); TTL of one candle period for the timeframe. Identical setups reuse the prior VT run instead of burning a fresh backtest. Cache hit surfaced in the UI as "validated against run from <time>". **DoD:** two identical XAUUSD-H4 signals inside the TTL trigger exactly one VT run; changing the stop by one pip busts the cache.
- [ ] **Observability + quotas:** VT calls traced with signal_id correlation; VT run duration/failure rate and **cache hit rate** on the operator dashboard; per-tenant validation quota enforced pre-enqueue (validations are compute-heavy).

---

## Phase VT-B — Demo-account execution (two human taps, always)

**Context:** VT's connector layer supports paper-account order placement (Alpaca, Tiger, OKX, Binance, Futu) behind a mandate system — user-committed bounds (symbol universe, order size, exposure, leverage, daily cap), fail-closed pre-trade gate, filesystem kill switch, audit ledger. **Gap:** no FX/OANDA execution connector exists upstream. Since FX is our primary market, this must be solved in this release, not waved at.

- [ ] **FX demo execution — decide and build (do this task first).** Options: (a) contribute an **OANDA practice-account connector** upstream to VT (MIT, connector-first architecture, needs a structural paper/live guard per their rules) — preferred, unblocks FX and XAU demo orders properly; (b) **MT5 demo bridge** via VT's MQL5 export for semi-automatic execution; (c) equities/crypto paper only, FX manual. Spike (a) first. Record the decision and rationale in `docs/execution-fx.md`. **DoD:** a EURUSD **and** an XAUUSD demo order execute end to end via the chosen path, or the manual flow is documented and wired into the UI.
- [ ] **Connector + mandate provisioning:** demo accounts (OANDA practice for FX/XAU; Alpaca paper for equities; OKX/Binance testnet for crypto); credentials encrypted at rest in the admin panel; one VT connector profile per tenant execution config; mandate committed as **paper-only** with conservative caps. **DoD:** any live-mode connector config is rejected at our adapter layer before it ever reaches VT — proven by test.
- [ ] **Execute-on-demo flow:** qualified signal → tap Execute → server-side tier + mandate validation → confirmation sheet (instrument, direction, lot size, entry, SL/TP in pips, risk in account %, mandate capacity remaining) → second tap → `trading_place_order` to the paper profile → persist `paper_orders` with the VT audit reference. **DoD:** an integration test proves no API path can create an order without the explicit confirm step; every order row links Harmony user → signal → VT ledger entry.
- [ ] **Demo Portfolio tracking:** poll/subscribe VT connector positions and fills into `paper_positions`; render a distinct **Demo Portfolio** section on the Executive Dashboard (never commingled with the Phase 6 tracked real holdings) — open positions with live P&L in pips and currency, closed-trade history, equity curve, win rate, expectancy. **DoD:** an XAUUSD demo position opens, updates, hits TP, and closes with correct pip and currency P&L.
- [ ] **Kill switch:** one-tap "Halt all demo trading" in Harmony, tenant-scoped, engages VT's kill switch, state visible in the app header while active. **DoD:** engaging it blocks new orders instantly.
- [ ] **Outcome loop:** paper fills feed the Phase 8 outcome tracker and Phase 10 performance analytics as an `execution=paper` cohort — realized paper P&L vs signal expectancy, sliced by strategy/pair/timeframe. This is the evidence base VT-C's gate reads.

---

## Phase VT-C — Automated paper trading + unified notification pipeline

**Context:** two jobs here. (1) Let proven cohorts trade the demo account on a schedule. (2) Make execution the *terminus* of the notification pipeline — the user's final, actionable alert should come from the execution layer ("XAUUSD long filled at 2043.20, SL 2038.00"), not from the analysis layer.

**Live-money execution does not ship in this release.** Routing real orders for retail users is a regulatory question (order routing, licensing by jurisdiction, suitability), not an engineering one. Automation here means *scheduled paper execution only*. The path to live is a bring-your-own-broker model with user-owned mandates, and it starts with legal review — the memo below is that starting point.

- [ ] **Notification pipeline unification:** make Vibe-Trading's execution events the terminal stage of the Phase 5 dispatcher. Full lifecycle, one coherent thread per signal: `analysis.completed` → `signal.created` → `signal.validated` (conviction crossed threshold) → `order.placed` → `order.filled` → `stop.moved` / `tp.hit` / `sl.hit` → `position.closed` (with realized P&L). Execution-sourced events carry the highest priority and bypass digest batching. **DoD:** a full XAUUSD H4 cycle produces a correctly ordered, correctly deduplicated notification thread across push, in-app, and email; quiet hours never suppress a fill or stop-loss alert.
- [ ] **Track-record gate:** per (strategy, pair, timeframe) cohort, compute rolling paper performance from VT-B's outcome data; eligibility requires N≥30 closed paper trades, positive expectancy, and max-drawdown within bound (thresholds tenant-configurable, conservative defaults). **DoD:** a cohort below threshold cannot be enabled for automation — enforced server-side, not just hidden in the UI.
- [ ] **Scheduled paper execution (opt-in, Institutional tier):** eligible signals above the conviction threshold auto-place **paper** orders within mandate bounds, with per-day order cap, session-window restriction, idempotency keys, and the kill switch. Every auto-order pushes a notification with a one-tap "halt this cohort" action. **DoD:** disabling the toggle or hitting any cap stops placement immediately; chaos test kills the worker mid-order with zero duplicate placements.
- [ ] **Autonomy dashboard:** per-cohort gate status and progress toward eligibility, auto vs manual paper performance side by side, mandate consumption, and a joined audit trail (Harmony decisions + VT execution ledger) — every automated trade traceable back to the debate that produced it.
- [ ] **Live-trading readiness memo (document only, zero code):** regulatory questions by target jurisdiction, licensing considerations, BYO-broker mandate architecture, suitability and disclaimer requirements, insurance. This is the input to a legal review that must happen before any live execution work is ever scheduled. **DoD:** memo written and reviewed by Dan; no live code paths exist anywhere in the codebase (grep-verified in CI).

---

## Phase VT-D — Alpha Zoo + Shadow Account (the two features the sidecar gives you almost free)

**Context:** the `vibetrading` container is already running by VT-A, which means two substantial product surfaces are mostly UI work, not engine work. Alpha Zoo = 460 pre-built quant factors (Qlib158, Alpha101, GTJA191, academic, PIT-safe fundamental) benchable in one call, with IC/IR scoring and alive/reversed/dead categorisation. Shadow Account = parse a user's broker journal, diagnose behavioral biases, extract their implicit rules, backtest the shadow strategy, and quantify the gap between what they did and what their own rules (or ours) would have done. Both are Institutional/Professional-tier differentiators.

**Alpha Zoo → Strategy Lab enrichment**

- [ ] Alpha bench bridge: worker job calling VT's `alpha bench` / `alpha compare` against a tenant's universe (watchlist or custom symbol set) and period; results parsed into `alpha_benchmarks` (alpha_id, zoo, IC mean/std, IR, IC-positive ratio, sample count, categorisation). Long-running → own arq queue with SSE progress (reuse the hub). **DoD:** benching `gtja191` on a 20-symbol watchlist completes and persists ranked results; killing the container mid-bench leaves a clean `failed` state.
- [ ] Alpha Library UI in Strategy Lab: browse/search the 460 factors by zoo and category, view formula + source + license attribution, bench a selected zoo or shortlist against the user's universe, head-to-head compare view ranked by IC/IR with gap-to-leader. Frost-glass, same chart language as `/validation`. **DoD:** a user can go from "which momentum factors still work on my FX watchlist" to a ranked answer without leaving Harmony.
- [ ] FX/metal applicability guard: most of these zoos are cross-sectional equity factors — they are **not** all meaningful on a 6-pair FX universe. Tag each zoo/family with the asset classes it's valid for, and refuse (with an explanation, not a silent bad number) benches that don't make statistical sense. **DoD:** attempting to bench `gtja191` on a 4-symbol FX watchlist returns a clear "insufficient cross-section / not applicable" explanation rather than a meaningless IC.
- [ ] Gating + cost: Professional/Institutional tiers; pre-run cost estimate; counts against the tenant's compute quota.

**Shadow Account → "what your discipline cost you"**

- [ ] Journal upload surface: broker export upload (CSV and the formats VT parses), column-mapping preview, validation, and a clear consent step. Reuses Phase 12's hardened upload path; journals are PII and inherit tenant isolation, encryption at rest, and GDPR export/delete. **DoD:** an uploaded journal is readable by no other tenant (integration test); account deletion removes journals and derived artifacts.
- [ ] Behavior diagnostics: run VT's journal analysis → persist trading profile (holding days, win rate, PnL ratio, drawdown) and bias diagnostics (disposition effect, overtrading, momentum chasing, anchoring) into `trading_profiles`. **DoD:** a sample journal produces a populated profile with all four bias checks.
- [ ] Shadow strategy run: extract the user's implicit rules, backtest the shadow, and produce the gap analysis — rule breaks, early exits, missed signals, counterfactual trades, and the P&L delta. Persist as a report artifact. **DoD:** the report quantifies "you left X on the table" with the trades that produced the number.
- [ ] **Harmony adherence comparison (our differentiator, not upstream's):** for the period covered by the journal, compare the user's actual trades against Harmony's signals on the same instruments — where they agreed, where the user overrode a signal, and what each choice cost or earned. **DoD:** a journal overlapping a period with recorded signals produces an agreement/override table with realized P&L per bucket.
- [ ] Shadow Account UI + export: report surface in the frost-glass language, PDF export with tenant branding, and a notification when analysis completes (Phase 5 channels).
- [ ] Wellbeing guardrail: this feature tells people they lost money through their own behavior. Frame it as diagnostic and improvable, never as judgment; no dark-pattern nudging toward more trading or larger size. Copy reviewed explicitly for this. **DoD:** copy review signed off; no metric in the UI rewards trade frequency or leverage.

---

## Pre-deployment release gate (run before Phase 13)

- [ ] Full E2E in CI against the compose stack: XAUUSD H4 → analysis → signal → VT validation → conviction → demo execution (two taps) → fill → dashboard → notification thread. Repeat for EURUSD-M15, AAPL-D1, an option, BTCUSD-H1.
- [ ] Chaos: kill vibetrading, worker, and redis independently under load — graceful degradation, no orphaned orders, no lost validations, SSE reconnect replay intact.
- [ ] Cost audit: real measured cost per analysis and per validation, by asset class and timeframe, feeding final tier pricing.
- [ ] Security: VT sidecar unreachable from outside the compose network (verified), broker credentials encrypted at rest, live-mode config rejection tested, `grep` gate confirming no live-execution code path exists.
- [ ] Docs: `docs/execution-fx.md`, `docs/engine-patches.md`, white-label guide updated with the new FX/validation surfaces.

---

## Standing backlog (explicitly deferred, not part of this release)

Only one thing are deferred, and both for reasons other than scope:

- **Live-money execution** — blocked on the VT-C legal review memo, not on engineering.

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
