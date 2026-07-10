# 5. User Journeys & Wireframes

Personas: **Ray** (retail swing trader, Pro tier), **Ana** (buy-and-hold investor, Free→Pro), **Op** (tenant operator/admin).

---

## J1 · First analysis (activation journey — the funnel PostHog measures)

Sign up → onboarding asks for 3 watchlist tickers → dashboard shows "Run your first AI analysis" CTA → Ray picks NVDA → **Command Center opens instantly in queued state** → pipeline lights up node by node (~3–6 min) → push notification "NVDA deep-dive ready — PM rating: BUY (4/5)" → verdict card → "Add to watchlist" + "View full memo". Key rule: *never a blank spinner* — the pipeline visualization is the loading state.

## J2 · Command Center (Module 2 — centerpiece)

```
┌──────────────────────────────────────────────────────────────────────┐
│ NVDA · 2026-07-10   ● RUNNING   claude-fable-5 / haiku · 2 rounds  $0.84 │
├──────────────────────────────────────────────────────────────────────┤
│  ANALYSTS          RESEARCH           TRADER      RISK        PM     │
│  [✓ Fundamentals]  [🐂 Bull]⚔[🐻 Bear] [◐ Trader]  [ Risk ]   [ PM ]  │
│  [✓ Sentiment]        round 2/2                                      │
│  [✓ News]          [✓ Research Mgr]                                  │
│  [✓ Technical]                                                       │
├───────────────────────────────┬──────────────────────────────────────┤
│ LIVE REASONING  ▾ Trader      │ BULL vs BEAR                         │
│ "Momentum + earnings beat     │ 🐂 Margins +6 qtrs straight…         │
│  suggest staged entry near    │ 🐻 Valuation assumes flawless…       │
│  demand zone 172–176…"        │ ── round 2 ──                        │
├───────────────────────────────┴──────────────────────────────────────┤
│ VERDICT  ★★★★☆ BUY · 78% conf · horizon 2–6 wks   [PM hit rate 71%] │
│ Research tool — not investment advice.                               │
└──────────────────────────────────────────────────────────────────────┘
```

Reload/reconnect replays history via `Last-Event-ID`; a worker crash shows a subtle "resumed from checkpoint" toast, not a restart.

## J3 · Executive Dashboard (Module 1)

```
┌ Portfolio $128,450 ▲1.2% ┐┌ P&L today +$1,540 ┐┌ Win rate 64% ┐┌ Sharpe 1.31 ┐
├──────────────────────────┴┬──────────────────────┬───────────────────────────┤
│ Performance (area, 6M)    │ Allocation (donut)   │ AI CONVICTION              │
│                           │                      │ NVDA ★★★★☆ · MSFT ★★★★★   │
├───────────────────────────┴──────────────────────┼───────────────────────────┤
│ Market sentiment: Greed 71 · Active analyses: 2  │ WATCHLIST + signals        │
└──────────────────────────────────────────────────┴───────────────────────────┘
```

## J4 · Research Terminal (Module 3)

Ana searches "MSFT" → tabbed memo (Overview | Fundamental | Technical | News | Sentiment | History), each tab rendered from `agent_outputs.structured` via `MemoRenderer` — executive summary first, evidence collapsible, never raw agent text. Sticky sidebar: quote + candles (Lightweight Charts), latest rating, "Run fresh analysis" (quota-aware), Export PDF (Pro+). History tab = past decisions with realized outcome chips (▲ +8.2% vs SPY).

## J5 · Trade Ideas Center (Module 4, v1.1)

Filterable feed of `SignalBadge` cards: direction, entry zone, stop/target rails on a mini-chart, position size suggestion, confidence, expandable reasoning + risk factors + horizon. Acting on one fires `signal_acted_on`. Watchlist tickers pinned on top.

## J6 · Portfolio Intelligence (Module 5, v1.1)

Manual add / CSV wizard (column-mapping preview → validate → import report). Views: exposure by sector/asset, concentration flags ("NVDA is 34% of portfolio — concentration risk"), diversification score, AI recommendations cross-referencing latest decisions against holdings ("You hold TSLA; last analysis rated it 2/5 — review?" → deep-link to memo).

## J7 · Agent Performance Analytics (Module 7 — the differentiator)

Surfaces the engine's reflection loop: per-agent accuracy trend lines, table of decisions vs realized return + alpha vs SPY, "what the PM learned" panel quoting recent reflections from the decision log, signal effectiveness by rating tier (do 5/5 calls beat 4/5?). Copy frames it honestly: sample sizes shown, no cherry-picking.

## J8 · Market Intelligence Hub (Module 6)

Overview strip (indices, VIX, fear/greed) → sector rotation heatmap → economic calendar (watchlist-relevant rows highlighted) → trending tickers with one-tap "Analyze".

## J9 · Strategy Lab (Module 8, v1.2)

Pick strategy template → parameters → backtest run (worker job, progress bar) → equity curve vs SPY, drawdown, trade list → save/compare strategies side by side. Professional+ tier.

## J10 · Operator: white-labeling a tenant (Op)

Admin → Branding: upload logos, pick palette/fonts (live preview pane renders actual dashboard with new tokens), set email from-name → Save → change is live on next page load, no redeploy. → LLM config: pick provider + deep/quick models + debate rounds, set monthly spend cap → test-run button validates the key. → Templates: edit notification copy with variable placeholders, send test to self. Every change lands in `audit_log`.

## J11 · Notification lifecycle

Analysis completes → dispatcher checks per-type/per-channel prefs → quiet hours (user TZ) defer non-urgent → frequency cap → push (deep-links to verdict), email (branded React Email, one-tap unsubscribe), bell badge. Preferences page = matrix of type × channel toggles + quiet hours + digest cadence.
