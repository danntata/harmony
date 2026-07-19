# Harmony Capital

**AI hedge-fund platform.** Harmony wraps a
multi-agent research engine ([TradingAgents](https://github.com/TauricResearch/TradingAgents))
in a full product: it analyzes any instrument with a debating team of AI
analysts, turns high-conviction verdicts into concrete trade ideas with entry
/ stop / target levels, gets each idea a *second opinion* from a quantitative
backtest engine, lets an operator execute those ideas on a **paper account**
behind a deliberate two-tap flow, and tracks the results — all streamed live,
all tenant-isolated, all running in Docker.

> **Harmony produces research and analysis. It is not investment advice, an
> offer, or a recommendation to buy or sell any security. No live money is
> ever traded by this platform — every execution path is demo/paper only, by
> construction.**

---

## Table of contents

1. [The mental model](#1-the-mental-model)
2. [Architecture at a glance](#2-architecture-at-a-glance)
3. [The engines — who does what](#3-the-engines--who-does-what)
4. [Core concepts you'll see everywhere](#4-core-concepts-youll-see-everywhere)
5. [The pages](#5-the-pages) — every screen, what it's for, how to read it
6. [Cards, dials & sidecars reference](#6-cards-dials--sidecars-reference)
7. [The analysis lifecycle, end to end](#7-the-analysis-lifecycle-end-to-end)
8. [Roles & access](#8-roles--access)
9. [The hard safety boundary](#9-the-hard-safety-boundary)
10. [Running it](#10-running-it)
11. [Configuration](#11-configuration)
12. [Repository layout](#12-repository-layout)

---

## 1. The mental model

Think of Harmony as a **research desk with two independent teams and an
operator**:

- **The AI Fund** (TradingAgents) is the discretionary team. Analysts study an
  instrument from several angles, a bull and a bear argue it out, a trader
  proposes a plan, a risk committee stress-tests it, and a portfolio manager
  issues a verdict with a 1–5★ rating and a confidence level. When the verdict
  is convicted (a 4–5★ buy or a 1–2★ sell), it becomes a **trade idea** with
  real entry, stop, and target prices.

- **The Quant Desk** (Vibe-Trading) is the empirical team. It never reads the
  news — it takes the *exact geometry* of a trade idea (entry zone, stop,
  target, timeframe) and **backtests that setup** against history with Monte
  Carlo and walk-forward validation, returning a win rate, expectancy,
  drawdown, and an empirical confidence.

- The two verdicts are blended into a single **composite conviction score** —
  the headline number you see on every idea. Agreement is reassuring;
  disagreement (a "contested" signal) is where an operator's judgment earns
  its keep.

- **The Operator** can execute a qualified idea on a **paper account** (two
  deliberate taps, never automatic without gates), annotate and judge signals,
  and — through the streamed **Fincept Terminal** — drive the whole pipeline
  from a professional command deck. The operator can *trigger, judge, and
  annotate*; the operator can **never place a real order**.


---

## 2. Architecture at a glance

Ten containers, one `docker compose up`. Nothing here needs an external
account to *run* (a deterministic stub engine exercises the entire stack
keyless); API keys only unlock *real* model output and live market data.

| Service | Role |
|---|---|
| **web** | Next.js 15 (App Router, Tailwind v4) — the whole UI |
| **api** | FastAPI gateway: REST + Server-Sent Events with Postgres-backed replay; the *only* tenant-aware public surface |
| **worker** | arq worker: runs analyses, advances signal lifecycles, snapshots portfolios, sends notifications, drives paper execution |
| **worker-validation** | dedicated low-priority arq queue so heavy backtests never starve analysis jobs |
| **vibetrading** | the Quant Desk sidecar (validation + Alpha Zoo + Shadow); **internal network only, no published ports** |
| **operator-api** | MCP server the Fincept deck talks to — read + judge tools, **no execution tool** |
| **fincept** | Fincept Terminal (native Qt6 app) streamed over KasmVNC; **internal only**, reached through the authenticated Terminal tab |
| **postgres** | PostgreSQL 16 + pgvector; every tenant table is Row-Level-Security isolated |
| **redis** | arq queues, pub/sub for live events, rate-limit & quota counters, caches |
| **mailhog** | dev email sink (Resend/SMTP replaces it in prod) |

```mermaid
flowchart LR
    U[Operator / User] -->|browser| WEB[web · Next.js]
    WEB -->|REST + SSE| API[api · FastAPI]
    API -->|enqueue| REDIS[(redis)]
    API --> PG[(postgres · RLS)]
    REDIS --> WK[worker]
    REDIS --> WV[worker-validation]
    WK -->|imports| ENG[[packages/engine · TradingAgents]]
    WK -->|persist + publish events| PG
    WK --> REDIS
    WV -->|backtest a setup| VT[vibetrading sidecar]
    WK -->|validate signal| VT
    FIN[fincept · Qt6 stream] -->|KasmVNC via authed proxy| API
    OPMCP[operator-api · MCP] --> PG
    OPMCP --> REDIS
    FIN -.->|MCP: read & judge, never execute| OPMCP
```

**Key invariants baked into the design:**

- The worker **persists an event before publishing it**, and SSE **replays
  from Postgres** on reconnect (`Last-Event-ID`) — so a dropped connection or
  a restarted replica never loses the stream.
- Engine imports of TradingAgents live **only** in `packages/engine`. The rest
  of the platform talks to an abstract `Runner`.
- The Quant Desk and Fincept are **sidecars, not pipeline stages** — the
  automated spine runs to completion whether or not they are up. Their death
  degrades gracefully (a validation lands `unavailable`, a signal is never
  harmed).

---

## 3. The engines — who does what

### 3.1 TradingAgents (the AI Fund) — `packages/engine`

The analysis engine. Runs inside the **worker**. It has two interchangeable
implementations behind one interface (`ENGINE_MODE`):

- **StubRunner** (`ENGINE_MODE=stub`, the default) — a deterministic, keyless
  simulation seeded by `(ticker, trade_date[, timeframe, as_of])`. It emits the
  *exact same event shapes* as the real engine, so the whole platform —
  streaming, signals, validation, execution, notifications — works end to end
  with no API keys and reproducible results. This is what powers local dev and
  the test suite.
- **RealRunner** (`ENGINE_MODE=real`) — the genuine multi-agent
  [TradingAgents](https://github.com/TauricResearch/TradingAgents) LangGraph
  graph, streamed via `astream_events`. Needs an LLM key and market-data keys.

**The agent team** (the nodes you watch light up in the Command Center):

| Agent | Lens it argues from |
|---|---|
| **Market / Technical Analyst** | price action, indicators, structure |
| **Sentiment Analyst** | social & positioning sentiment |
| **News Analyst** | headlines, events, catalysts |
| **Fundamentals Analyst** | valuation & financials *(equities/options only)* |
| **Bull vs Bear debate** | N rounds of thesis vs counter-thesis |
| **Trader** | turns the debate into a concrete plan |
| **Risk committee** | Aggressive / Neutral / Conservative stress-test |
| **Portfolio Manager** | final verdict: action + 1–5★ rating + confidence |

**Per-asset-class analyst profiles** (FX-A): a *Fundamentals* analyst makes no
sense on EUR/USD, so the engine composes the team by asset class:

- **fx, metal, index, crypto** → Technical + News + Sentiment
- **equity, option** → all four (adds Fundamentals)

**Engine patches** (documented in [`docs/engine-patches.md`](docs/engine-patches.md)):
FX-precision-aware data fetching, spot-gold pricing, and intraday/H4 resampling
cut at the as-of anchor — so the same engine handles a 5-decimal FX pair and a
US equity correctly.

### 3.2 Vibe-Trading (the Quant Desk) — the `vibetrading` sidecar

A pinned, MIT-licensed backtest engine ([HKUDS/Vibe-Trading](https://github.com/HKUDS/Vibe-Trading))
that Harmony drives server-to-server. It provides three things:

1. **Signal validation** — backtests a signal's *exact setup* and returns win
   rate, expectancy, max drawdown, Monte-Carlo confidence, walk-forward
   windows, an equity curve, and a trade log. (Feeds the [Validation page](#validation-page).)
2. **Alpha Zoo** — a catalog of **460 pre-built quant factors** (academic,
   Alpha101, GTJA191, Qlib158, fundamental) that can be *benched* against fixed
   universes (S&P 500, CSI 300, BTC/USDT) and scored by IC/IR with
   alive/reversed/dead categorization. (Powers the [Lab](#lab-page).)
3. **Shadow analysis** — the agentic journal deep-dive behind the
   [Shadow Account](#shadow-page) (credits-gated).

It is **internal-network-only** — the worker is its sole caller; the host
cannot reach it. A per-tenant daily **quota** guards its compute.

### 3.3 Fincept Terminal (the operator deck) — the `fincept` sidecar

The full native **Fincept Terminal** (C++/Qt6 desktop app, 50+ screens)
containerized on a KasmVNC base and **streamed into Harmony as an
authenticated tab**. It's a parallel operator surface, *never* a pipeline
stage — the automated spine runs whether or not it's up. See the [Terminal
page](#terminal-page).

### 3.4 The Operator API — `apps/operator-api`

An **MCP server** the Fincept deck (or any MCP client) uses to reach the
pipeline: read tools (`list_signals`, `get_signal_thread`, `explain_signal`,
`compare_signals`, `get_signal_provenance`, `get_report`,
`get_demo_positions`, `get_performance`), an async `trigger_analysis`
(fire-and-forget, returns a task id in under 2 s), and judgment writes
(`set_signal_status`, `attach_operator_note`). **It exposes no order-placing
tool — a test asserts the absence.** Direction of control is one-way: Fincept
queries and judges; the pipeline never depends on Fincept.

---

## 4. Core concepts you'll see everywhere

### Asset classes

Every symbol is classified into one of six classes, which drives price
precision, the analyst team, benchmarks, and pip math:

`fx` · `metal` · `crypto` · `equity` · `index` · `option`

Formats accepted: compact FX/metal pairs (`EURUSD`, `XAUUSD`, optional trailing
`+` CFD marker), crypto (`BTCUSD`, `BTC-USD`), equities (`AAPL`), and OCC option
symbols (`AAPL261218C00250000`).

### Timeframes

`15m` · `1h` · `4h` · `1d`. Intraday timeframes (`15m/1h/4h`) carry a **session
clock** for FX/metals and a candle-close scheduler. A signal's **expiry** is a
fixed number of its own bars past its anchor (8 bars for 15m, 6 for 1h/4h, 21
for 1d), weekend-aware for FX so the Friday-close gap doesn't count.

### Signals (trade ideas)

When the Portfolio Manager's verdict is convicted, the worker derives a
**signal**: a direction (buy/sell/watch), an entry zone, a stop, a target, a
suggested position size, and an expiry. Signals advance through a lifecycle —
`active` → `triggered` (target hit) / `stopped` (stop hit) / `expired` — as the
price-alert engine evaluates them every 10 minutes.

### Conviction score

The headline number on every idea. A **versioned, configurable blend** of:

- the **AI Fund's** debate-derived confidence, and
- the **Quant Desk's** empirical score (from win rate, MC confidence, drawdown).

Both components are stored separately so the score is reproducible and a
formula change only affects new rows. Rendered as a **[Conviction Dial](#conviction-dial)**.

---

## 5. The pages

Navigation (top bar). Admin-only entries are marked 🔒.

`Analyze` · `Strategy Hub` · `Ideas` · `Watchlist` · `Portfolio` · `Markets` ·
`Performance` · `Lab` · `Shadow` · `Autonomy` · `Terminal 🔒` · `Admin 🔒`

### Analyze / Executive Dashboard — `/`

The home screen and the analysis launcher.

- **Launcher**: type a ticker (and pick a timeframe for FX/metals) → starts an
  analysis and drops you into the **Command Center** to watch it stream.
- **Portfolio summary**: total value, day P&L, a monthly performance
  **sparkline**, an **allocation donut**, and **concentration warnings**.
- **Risk row**: top-position concentration %, a diversification score (1−HHI),
  and a Sharpe ratio once ≥30 daily snapshots exist (shows a "collecting data"
  state before then).
- **AI-vs-holdings**: for each held ticker, the latest PM rating, with a
  **divergence banner** when you hold something the fund rates poorly ("You
  hold X, PM rating is 2/5 — review").
- **Active analyses** panel: anything currently running, with a link back into
  its Command Center.

### Command Center — `/command-center/[id]`

The **live analysis stream**. This is where you watch the AI Fund think in real
time. Each agent node lights up as it runs:

- `analysis.started` → the run begins
- `agent.started` / `agent.reasoning` / `agent.completed` → per-agent
  streaming, with reasoning deltas
- `debate.round` / `debate.verdict` → bull-vs-bear rounds and the judge's call
- `decision.final` → the PM's verdict (action, rating, confidence)
- `analysis.completed` (with duration + cost) or `analysis.failed` (with a
  user-safe reason) or `analysis.canceled`

The stream is **resumable**: reload mid-run and it replays from where it left
off (Postgres-backed `Last-Event-ID`). Stub mode paces the events so you can
actually watch the pipeline; real mode streams as the model produces tokens.

### Research / Investment Memo — `/research/[ticker]`

The **finished report** for a ticker — the durable artifact of an analysis.

- **Decision block**: action, 1–5★ rating, confidence %, thesis summary, key
  risks, and horizon.
- **Section tabs**: Fundamental / Technical / News / Sentiment analysis, the
  **Bull-vs-Bear debate** rounds, and the **Risk** assessment. (FX/metal reports
  omit Fundamentals — that team wasn't on the desk.)
- **Price chart** with the asset-class-correct precision and interval, plus a
  **Session Clock** for FX/metals showing whether the market is open.
- **Timeframe selector** to view H4/M15/etc. reports for the same instrument.
- **Export PDF**: a tenant-branded investment memo.

### Strategy Hub — `/strategy-hub`

The **strategy-first entry point** — the inverse of "analyze this ticker."
Instead of *"what symbol do I trade?"* it asks *"what's my edge, and where does
it fit?"* Bring a strategy through **one door**: paste it, upload a PDF / DOCX /
MD / TXT, drop a **Pine script**, or upload a **screenshot** (OCR reads the
text off it). Harmony extracts it into a structured, **editable `StrategySpec`**
— key levels used, entry logic, confirmation, direction bias, applicable
markets & sessions, RR target — which you review and correct before saving to
your personal strategy library.

This is **Phase SIH** (Strategy Ingestion Hub) — a **two-tier funnel** that
inverts the entry point:

1. **SIH-A — ingestion + extraction** turns human insight into a structured
   `StrategySpec` (this page).
2. **SIH-B — the Scanner** sweeps the market universe and ranks every
   instrument by how well it *currently fits* the strategy (structural levels,
   session, bias), each with a human-readable reason. Cheap, deterministic,
   keyless — this is what makes "scan every market" affordable. Launched from
   the "Scan market" button on a saved strategy.
3. **SIH-C — Mission Control** (`/mission-control/[scanId]`) escalates only the
   **top matches** into the existing analysis → validation → conviction
   pipeline, and shows the whole workflow as one live stream: *Understanding →
   Scanning N markets → Top matches → Running debate → Recommendation.* The
   expensive multi-agent debate fires on exactly the top few, never the whole
   universe; recommendations drill straight into the existing research,
   validation, and idea surfaces (with two-tap demo execution).

Extraction and the debates are LLM-gated (stub-first, like the engine); Pine is
parsed for concepts, never executed.

### Ideas / Trade Ideas — `/ideas`

The **actionable output** — convicted verdicts turned into trade setups. Two
views: `active` and `closed`. Each idea is an **[Idea Card](#idea-card)**
(see §6). This is also where an operator **executes on demo** via the two-tap
flow, if execution is enabled.

### Validation — `/validation/[signalId]`

The **Quant Desk's full verdict** on a single signal — a first-class quant
surface, not a JSON dump. You reach it by clicking the conviction chip on any
idea.

- **Header**: the two verdicts side by side — *AI Fund verdict* vs *Quant
  desk* — and the composite **Conviction Dial**.
- **Metric tiles**: win rate, expectancy, max drawdown, Monte-Carlo confidence,
  and excess vs benchmark — color-coded good/bad.
- **Backtested equity curve** + **drawdown profile** of the exact setup.
- **Trade-outcome histogram** (R-multiple / P&L distribution across trades).
- **Walk-forward windows** table and a **trade-level attribution** table.
- **States**: a *pending* validation self-refreshes; *unavailable* / *failed*
  states are designed and explain themselves (e.g. the quant engine needs LLM
  credits, so the verdict is degraded, not fabricated).
- **Cache banner**: "validated against run from <time>" when an identical setup
  reused a prior backtest instead of burning a fresh one.

### Watchlist — `/watchlist`

Instruments you're tracking, each with its latest AI rating.

- **Timeframe** per item and an **auto-analyze** toggle (re-run on each candle
  close).
- Turning on auto-analyze for an intraday timeframe surfaces a **cost-confirm
  card**: it shows estimated runs/day and $/day and requires an explicit
  confirm before it commits you to recurring spend.

### Portfolio — `/portfolio`

Two clearly separated sections:

- **Tracked holdings** (your real positions, imported or entered): value,
  weight, day change, sector allocation, and CSV import.
- **[Demo Portfolio](#demo-portfolio)** (paper execution results) — appears
  only when demo execution is enabled, and is **never commingled** with real
  holdings. Open positions with live P&L, closed trades, an equity curve, win
  rate, expectancy, and the **kill switch**.

### Markets — `/markets`

A macro dashboard: sector **heatmap**, market **breadth**, and an economic
**calendar** — context for the desk.

### Performance — `/performance`

Outcome analytics from closed signals: outcome distribution, effectiveness by
star-rating tier, a monthly win-rate trend, and realized alpha vs benchmark per
idea. Also surfaces **paper cohorts** — realized paper-execution performance by
`(instrument, timeframe)` — which is the evidence base the automation gate
reads.

### Lab / Strategy Lab — `/lab`

Two tools:

- **Strategy backtester**: define/parameterize a strategy and backtest it.
- **[Alpha Zoo](#alpha-zoo)**: browse the 460-factor library by zoo and theme,
  read each factor's formula and license attribution, and **bench** a zoo
  against a supported universe. Results come back ranked by IC/IR with
  alive/reversed/dead chips and a gap-to-leader. FX/metal watchlists are
  **refused with an explanation** (cross-sectional factors need breadth a few
  pairs can't provide) rather than returning a meaningless number.

### Shadow / Shadow Account — `/shadow`

*"What your discipline cost you."* Upload a broker journal (CSV) and Harmony
shows you your own patterns — framed as diagnostic and improvable, never as
judgment.

- **Upload → mapping preview → explicit consent** (journals are PII: encrypted,
  RLS'd, private to you, GDPR-deletable).
- **Trading profile**: closed trades, win rate, average holding, win/loss
  ratio, max drawdown.
- **Four behavioral diagnostics**, each with its evidence and a
  process-oriented improvement note: *disposition effect* (holding losers,
  cutting winners), *overtrading* (revenge re-entries), *momentum chasing*
  (late entries), *anchoring* (round-number exits).
- **Harmony adherence** (the differentiator): for the journal's period, bucket
  your trades against Harmony's signals on the same instruments — where you
  *agreed*, where you *overrode* a signal, and what each choice cost or earned.
- **Export PDF** and an in-app completion notification.

> **Wellbeing guardrail** (deliberate): no metric on this page rewards trade
> frequency or size. Verdicts always show their evidence; the PDF carries an
> explicit "these are measurable, changeable patterns — not a judgment of the
> person" line.

### Autonomy — `/autonomy`

The scheduled-paper-execution dashboard. Per `(instrument, timeframe)` **cohort**:
gate status and progress toward eligibility (N≥30 closed paper trades, positive
expectancy, drawdown in bound — enforced *server-side*, re-checked at every auto
placement), auto-vs-manual paper performance side by side, mandate consumption,
and a joined audit trail linking every automated trade back to the debate that
produced it.

### Terminal 🔒 — `/terminal`

The **Fincept Terminal** streamed live into Harmony (admin only). Behind
Harmony's own JWT auth, through an authenticated proxy — the container itself
publishes no ports. Fullscreen toggle and a connection-lost/reconnect state. A
banner reminds you of the boundary: **operator deck — view & judge, never
execute.**

### Admin 🔒 — `/admin`

Tenant control panel (admin/super-admin). Tabs:

- **Branding** — brand name, primary/accent colors (white-label, applied at
  runtime via CSS variables — no rebuild).
- **Users** — members and role assignment.
- **Engine** — LLM provider, deep/quick models, debate rounds.
- **Keys** — provider API keys, AES-GCM encrypted at rest (write-only; only the
  last 4 are ever shown).
- **Templates** — per-tenant notification copy overrides.
- **Usage** — analyses/day, cost, plus the **Quant Validations** tile (status
  counts, failure rate, cache-hit rate, avg duration, today's quota) and a
  **Sidecar services** health row (vibetrading + fincept reachability/latency).
- **Audit** — the admin action log.

Also here: **execution config** (paper broker profile, mandate limits — all
paper-only, live configs rejected at the adapter) and the **kill switch**.

### Settings — `/settings/notifications` · `/settings/security`

- **Notifications**: per-channel preferences (in-app / push / email), quiet
  hours (urgent types like fills and stop-losses bypass them), and the opt-in
  daily digest.
- **Security**: change password, enrol **TOTP MFA**, GDPR **data export** and
  **account deletion** (which revokes tokens platform-wide via a Redis denylist).

### Login / Legal — `/login` · `/legal`

Self-hosted auth (argon2 + JWT, optional MFA) and the disclosures page.

---

## 6. Cards, dials & sidecars reference

How to read the recurring UI pieces.

### Idea Card

The unit of the [Ideas page](#ideas--trade-ideas--ideas). Left to right / top
to bottom:

- **Ticker + direction pill** (BUY green / SELL red / WATCH steel) + **Asset
  Badge** + **star rating** + confidence % + horizon.
- **Rails strip** — a horizontal visual of the setup geometry: the entry zone
  (shaded band), the **stop** (red tick), the **target** (gold tick), and the
  **signal price** (neutral tick), each labelled with its price at the correct
  precision. One glance tells you the risk/reward shape.
- **Numbers row** — position size %, signal price, and for FX/metals the stop
  and target **distances in pips**.
- **Quant Chip** (right) — the [Conviction Dial](#conviction-dial) plus the
  validation status badge (*validating…* / *backtested* / *quant n/a*), the
  backtested win rate, and cache provenance. Click it to open the
  [Validation page](#validation-page).
- **reasoning & evidence** — expands the thesis, risk factors, and links to the
  full memo and the source analysis.
- **Execute on demo** — appears when demo execution is enabled; opens the
  two-tap confirmation sheet (see below).

### Conviction Dial

A radial gauge showing the composite conviction as a percentage. **Color tells
you the tier at a glance**: green ≥ 65%, gold ≥ 45%, red < 45%, grey when not
yet scored. On the Validation page it's flanked by the two component numbers
(AI Fund verdict and Quant desk) so you can see *why* the blend landed where it
did — a high AI verdict with a low quant score is a contested idea worth a
second look.

### Asset Badge

A small chip naming the asset class (fx / metal / crypto / equity / index /
option). It's the fastest way to know why a price shows 5 decimals, why a
Fundamentals section is or isn't present, or why a session clock appears.

### Session Clock

On FX/metal research and idea contexts: shows whether the market is currently
open (the FX week runs Sunday 22:00 → Friday 22:00 UTC) and, on intraday
timeframes, the current candle anchor. If it says closed, a fresh intraday
signal won't be generated until the session reopens.

### Two-tap Execute sheet

The **only** way a paper order is ever created. **Tap 1** ("Execute on demo")
validates everything server-side and opens a **confirmation sheet**: instrument,
direction, unit size, entry, stop & target (with pip distances), risk in
account %, the broker, and mandate capacity remaining. **Tap 2** ("Confirm
order") re-checks the mandate and kill switch and places the paper order. The
intent expires in two minutes; a kill switch engaged between taps blocks the
confirm. Every order links user → signal → broker transaction id.

### Demo Portfolio

The paper-execution panel on the Portfolio page. A **PAPER — NOT REAL MONEY**
badge, summary stats (open / closed / win rate / realized P&L / expectancy), a
realized-P&L equity curve, open-positions and closed-trades tables (with pip
and currency P&L and the close reason: tp / sl / manual / halt), and the
one-tap **Halt all demo trading** kill switch (any member can pull it; only an
admin resumes). When the switch is engaged, a **⛔ TRADING HALTED** badge
appears in the top nav platform-wide.

### Alpha Zoo (Lab widget)

Factor library browser + bench launcher. Zoo tabs with license attribution, a
searchable factor table (formula shown in LaTeX), a bench launcher with a
pre-run **cost estimate**, live SSE **progress**, and a ranked results table
with **alive / reversed / dead** categorization chips and IC/IR + gap-to-leader.
Benching an inapplicable universe (e.g. an FX watchlist) returns a clear
explanation, not a bad number.

### Notification Bell

Top-nav unread counter opening the notification thread. One coherent thread per
signal across its lifecycle: `analysis.completed` → `signal.created` →
`signal.validated` → `order.placed` → `order.filled` → `stop.moved` / `tp.hit`
/ `sl.hit` → `position.closed`. Execution-sourced events (fills, stops) are
highest priority and **bypass quiet hours and digest batching**.

---

## 7. The analysis lifecycle, end to end

```
POST /v1/analyses {ticker, timeframe}
   │  row in `analyses` + arq job enqueued
   ▼
worker runs the engine (stub or real)
   │  each event → persisted to `analysis_events` (replay)
   │             → published to Redis (live)
   ▼
GET /v1/analyses/{id}/events  (SSE, Last-Event-ID replay)   → Command Center streams it
   │
   ▼  on decision.final, if convicted:
create signal (entry / stop / target / size / expiry)       → Ideas page
   │  enqueue validate_signal on the dedicated queue (unless quota spent)
   ▼
worker-validation → vibetrading backtests the exact setup   → Validation page
   │  composite conviction stored (components kept separately)
   ▼
operator taps Execute → confirm → paper order → fill         → Demo Portfolio
   │  every lifecycle step emits a notification (one thread) → Notification Bell
   ▼
price-alert engine advances the signal every 10 min          → triggered / stopped / expired
   │  outcomes feed Performance analytics + the automation gate
```

If the Quant Desk is down, the signal still exists and its validation simply
reads `unavailable` with a retry — nothing downstream breaks.

---

## 8. Roles & access

- **member** — analyze, view ideas/validation/performance, manage their own
  watchlist and journals, execute on demo (when enabled), pull the kill switch.
- **admin / super_admin** — everything above, plus the Admin panel (branding,
  users, engine, keys, templates, usage, audit), execution config & mandates,
  the Fincept **Terminal**, and resuming the kill switch.

Isolation is enforced at the database: every tenant table has **forced
Row-Level Security** and the app connects as a non-superuser role, so a missing
`WHERE` clause cannot leak across tenants. Journals are additionally
**owner-scoped** — another member of the same tenant cannot read them.

---

## 9. The hard safety boundary

**No live-money order execution ships anywhere in this platform. This is
structural, not a setting:**

- Execution flows only through Harmony's deterministic, audited **two-tap paper
  flow**. The broker adapter pins the OANDA **practice** host as a module
  constant — there is no code path that accepts a live host or live account
  type, and configs that try are rejected at the adapter (test-asserted, 9
  cases).
- The **Operator API exposes no order-placing tool** — Fincept can trigger
  analyses, change signal status, and annotate; it can never place an order. A
  test asserts the tool surface contains no execution capability.
- A CI **grep gate** confirms the live-broker host string exists nowhere in
  shipped source.
- Scheduled paper execution is gated on a **track record** (N≥30 closed paper
  trades, positive expectancy, bounded drawdown), a conviction threshold, a
  session window, a per-day cap, the mandate, and the kill switch — all
  re-checked at every placement.

The path to live trading is a documented, legal-review-first process
([`docs/live-trading-readiness.md`](docs/live-trading-readiness.md)); no live
code paths exist today.

---

## 10. Running it

Everything runs in Docker. The default **stub** engine needs no keys.

```bash
cp .env.example .env
docker compose up --build
```

Open **http://localhost:3000**, register or sign in, enter a ticker, and watch
the Command Center stream. MailHog's dev inbox is at **http://localhost:8025**.

**Run the real engine** (needs an LLM key + market-data keys in `.env`):

```bash
# .env: ENGINE_MODE=real, ENGINE_REAL=1, ANTHROPIC_API_KEY=..., ALPHA_VANTAGE_API_KEY=...
docker compose up --build worker
```

**Run the full pre-deployment gate** (unit + integration + chaos + security,
against the live stack):

```bash
make release-gate      # → "RELEASE GATE: PASS"
make skeleton-check    # quick walking-skeleton smoke (auth + a stub stream)
```

**First-time Fincept setup** (the streamed terminal's PIN/connectors) is a
one-time pass documented in [`docs/fincept-setup.md`](docs/fincept-setup.md).

---

## 11. Configuration

All via `.env` (see `.env.example`). The knobs you'll actually touch:

| Variable | What it controls |
|---|---|
| `ENGINE_MODE` | `stub` (keyless, deterministic) or `real` (TradingAgents) |
| `ENGINE_REAL` | build arg — `1` installs `tradingagents` into the worker image |
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` | LLM for the real engine **and** the Quant Desk's agentic runs |
| `ALPHA_VANTAGE_API_KEY` · `TWELVEDATA_API_KEY` · `FRED_API_KEY` | market data (equities / FX+metal / macro) |
| `LLM_PROVIDER` · `DEEP_THINK_LLM` · `QUICK_THINK_LLM` · `MAX_DEBATE_ROUNDS` | engine defaults (also per-tenant in Admin → Engine) |
| `ANALYSES_PER_USER_PER_DAY` · `TENANT_CONCURRENT_ANALYSES` | rate & concurrency limits |
| `VALIDATIONS_PER_TENANT_PER_DAY` · `ALPHA_BENCHES_PER_TENANT_PER_DAY` | Quant Desk compute quotas |
| `CONVICTION_W_HARMONY` · `CONVICTION_W_EMPIRICAL` | conviction-blend weights (formula v1) |
| `JWT_SECRET` · `SECRET_ENCRYPTION_KEY` | auth signing & at-rest encryption (**set your own in any real deployment**) |
| `VAPID_*` · `RESEND_API_KEY` / `SMTP_*` | web-push and email delivery |
| `FINCEPT_MAX_FPS` | idle-CPU cap on the streamed terminal |

---

## 12. Repository layout

| Path | What |
|---|---|
| `apps/web` | Next.js 15 frontend — every page and component above |
| `apps/api` | FastAPI gateway: REST + SSE, auth, RLS session management, the Fincept proxy |
| `apps/worker` | arq worker: analyses, signal lifecycle, paper execution, notifications, crons |
| `apps/operator-api` | MCP server for the Fincept command deck (read + judge, no execute) |
| `packages/engine` | the **only** code that imports `tradingagents`; StubRunner + RealRunner + engine patches |
| `packages/core` | shared SQLAlchemy models, instruments, timeframes, market data, signals, execution, validation & Alpha-Zoo bridges, Shadow logic |
| `infra/docker` | Dockerfiles (compose file at repo root) |
| `infra/migrations` | Alembic migrations (RLS policies live here) |
| `docs/` | architecture, schema, API, engine patches, execution & Fincept integration decisions, cost audit, roadmap — the design source of truth |
| `TASKS.md` | the build contract: every phase, its definition-of-done, and its status |

---

*Harmony Capital produces research and analysis. It is not investment advice.
No live money is traded by this platform.*
