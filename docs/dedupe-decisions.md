# Dedupe decision table (PS-B) — **awaiting Dan's review before any flag flips**

**Rule:** flags, not deletions. A "retire" surface keeps its code, schema, and
API route; only its nav entry drops and its page becomes a "moved to Terminal"
pointer. Flags are runtime-flippable from admin, default *off in personal
mode*. **Never** retire a Harmony capability in favour of a *metered* Fincept
module (see `docs/fincept-free-tier.md` — the inversion rule).

**How to read the column:** *keep* = pipeline-native, Fincept doesn't do it ·
*slim* = trim generic market widgets, keep the pipeline-specific parts ·
*retire-flag* = Fincept's **free** surface covers it better.

| Harmony surface | What it shows | Fincept free equivalent? | Decision | Rationale |
|---|---|---|---|---|
| **Analyze / Dashboard** (`/`) | portfolio value, day P&L, allocation donut, concentration, sparkline, watchlist strip, **AI conviction**, divergences, **active analyses** | partial — market widgets yes, pipeline widgets no | **slim** | Keep portfolio, AI-conviction, divergences, active-analyses (pipeline-native). The generic market-overview framing has no unique value over Fincept. |
| **Markets** (`/markets`) | sector heatmap, market breadth, econ/earnings calendar, trending | **yes** — Fincept's data browsing + charts + news + calendar are richer and 🟢 free | **retire-flag** | Pure market-overview; zero pipeline logic. Fincept is the better home. Route → pointer. |
| **Command Center** (`/command-center`) | live TradingAgents debate stream | no | **keep** | The core "watch the agents think" surface — unique to Harmony. |
| **Research** (`/research`) | per-instrument AI memos + history | no | **keep** | TradingAgents output; not a Fincept capability. |
| **Ideas** (`/ideas`) | convicted signals w/ entry/stop/target + quant chip | no | **keep** | The pipeline's actionable output. |
| **Validation** (`/validation`) | VT backtest verdict per signal | no (this *is* our house quant) | **keep** | Vibe-Trading, not Fincept's metered Quant Library. |
| **Strategy Hub** (`/strategy-hub`) | ingest → StrategySpec | no | **keep** | The strategy-first entry point; unique. |
| **Mission Control** (`/mission-control`) | scan → escalate → debate workflow | no | **keep** | The strategy-first funnel; unique. |
| **Portfolio** (`/portfolio`) | tracked holdings + **Demo Portfolio** (paper execution) | no (demo execution is VT-B) | **keep** | Demo P&L is pipeline output; not a Fincept feature. |
| **Lab / Alpha Library** (`/lab`) | strategy backtests + 460-factor Alpha Zoo | Fincept has a Quant Library, but it is **metered** | **keep** | **Inversion rule**: our Alpha Zoo is VT-backed, local, unlimited — it *beats* Fincept's paid Quant Library. Never defer. |
| **Shadow Account** (`/shadow`) | journal → behavioral diagnostics + adherence | no | **keep** | Unique to Harmony. |
| **Performance** (`/performance`) | signal outcome analytics, paper cohorts | no | **keep** | Pipeline analytics; not Fincept. |
| **Autonomy** (`/autonomy`) | scheduled-paper-execution gate + cohorts | no | **keep** | Pipeline automation; unique. |
| **Terminal** (`/terminal`) | the Fincept stream itself | — | **keep** | It *is* Fincept. |
| **Admin / Settings** | integrations, engine, flags, prefs | no | **keep** | Operate surface. |

## Net effect on the nav (feeds PS-C)

- **1 retire** (`/markets`) → a nav entry disappears, a route becomes a pointer.
- **1 slim** (dashboard) → **no-op on inspection.** The current dashboard
  (`apps/web/app/page.tsx`) renders only pipeline-native tiles — portfolio
  value, day P&L, since-first-snapshot, Sharpe, performance sparkline,
  allocation donut, concentration + AI-divergence alerts, active analyses.
  It has no indices strip, sector heatmap, or fear/greed widget, so there is
  nothing generic to trim. The slim decision is already satisfied.
- **12 keep** — every pipeline-native surface stays.

This is intentionally conservative: the leanness in PS-C comes mostly from
*grouping* the kept surfaces, not from deleting them. Only `/markets` is a true
duplication of Fincept's free capability.

## Data-source consolidation (PS-B task 4)

`/markets`'s **earnings/econ calendar** is its own Alpha Vantage
`EARNINGS_CALENDAR` consumer (`market.py`). If `/markets` is retired, that call
has no remaining UI consumer → **mark it optional** in the PS-A registry
(Alpha Vantage stays *required* for equity candles, but the calendar-specific
usage no longer gates anything). One line in the registry's required-set.

---

## ✅ Sign-off

- [x] **Dan reviewed and approved** this table (2026-07-22, "table is
      approved"). Only `/markets` retire + dashboard slim were proposed;
      implemented behind the `markets` runtime flag, both flag-states
      smoke-tested (`apps/api/tests/test_flags_flow.py`).
