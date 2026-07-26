# Harmony OS — UX Recommendations

**Scope:** UX and IA only. No code changes. Recommendations reference actual elements in
`index.html`, `dashboard.html`, `command-center.html`, `vibe-trading.html`,
`research-terminal.html`, `calendar.html`.

**Target read:** Bloomberg Terminal's density, Linear's navigational discipline, Stripe Dashboard's
restraint about what earns a pixel.

---

## 0. The one-sentence diagnosis

These are six beautifully rendered **posters of an application**, not an application: there is no
shell, no addressable state, no object model, and no destination after any action — and the visual
system currently spends its largest type on decoration while spending its smallest type on the
labels that tell an operator what they are looking at.

Everything below follows from that.

---

## 1. Navigation & Information Architecture

### 1.1 App shell model — persistent left rail, not a top bar

**Recommendation: a persistent left rail (collapsible), plus a thin page-owned context bar.**

The current top bar is doing four unrelated jobs in one 48px strip: an escape hatch
(`← Back to Showroom`), brand, primary navigation, and page context (`As of 25 Jul 2026 · 14:32 EST`
on dashboard, `Subject NVDA · $482.14` on command-center, `5 agents online` on vibe-trading, a
search field on research-terminal). Four pages, four different right-hand payloads, one shared
navigation. That is a shell fighting a page for the same real estate, and the page keeps winning.

Why a rail wins here specifically:

- **Destination count is going up, not down.** Five today; this analysis adds Orders, Positions,
  Settings, and a Strategies index. A top bar degrades past ~6; a rail does not.
- **Vertical space is not the constraint — horizontal attention is.** Every page already has a
  substantial page header (dashboard's greeting + timeframe row, research's `neu-deep` ticker
  header, command-center's title + PAUSE/STEP/REPLAY row). Stacking global nav above a page header
  produces two competing header bands. A rail removes one.
- **Persistent state needs a persistent home.** Agent liveness, market session state, connection
  freshness, and the kill-switch all need to be visible from every screen. A rail gives them a
  permanent anchor; a top bar gives them a slot that each page is currently overwriting.

**Rail contents (top to bottom):**

```
  ◇ Harmony OS                    ← brand, collapses to mark
  ─────────────────────
  ⌘K  Search                      ← palette trigger, always first
  ─────────────────────
  WORKSPACE
    Today                         ← was dashboard.html
    Positions                     ← new
    Orders                        ← new (the missing post-approval destination)
  INTELLIGENCE
    Agents                        ← was command-center.html
    Strategies                    ← was vibe-trading.html
    Research                      ← was research-terminal.html
  PLANNING
    Calendar
  ─────────────────────
  ⏸ Halt all agents               ← global kill-switch, pinned
  ● Live · 14:32 EST              ← data freshness, pinned
  D  Delacroix                    ← account
```

Two grouped sections plus planning is the right cut. It maps to how the work actually splits: *what
is true right now* (Workspace), *what the system thinks* (Intelligence), *what is coming*
(Planning). It also gives the two new destinations an obvious home rather than appending them to a
flat list of seven.

**Context bar (thin strip, page-owned, below rail top):**

```
Research  ›  NVDA          NVDA 482.14 ▲2.41%   Your position 4.1%      [⌘K]  [⏸]
```

Breadcrumb + **current subject** + subject-scoped facts. `command-center.html` already has the
right instinct with its `Subject · NVDA · $482.14` block — it is the single best navigational idea
in the current build and it exists on exactly one page and is static. Promote it to the shell (see
§5.5).

### 1.2 Route map

| Route | Was | Primary object |
|---|---|---|
| `/` → **Today** | `dashboard.html` | The book, right now |
| `/positions` | — (new) | Holdings; absorbs allocation detail |
| `/orders`, `/orders/:id` | — (new) | Order blotter — where Approve & Submit *lands* |
| `/agents` | — (new index) | Queue of decisions awaiting you |
| `/agents/decisions/:id` | `command-center.html` | One decision |
| `/strategies` | — (new index) | "Recently built", promoted to a real list |
| `/strategies/:id` | `vibe-trading.html` | One strategy + its backtest |
| `/research/:symbol` | `research-terminal.html` (NVDA hardcoded) | One security |
| `/calendar` | `calendar.html` | Catalysts affecting the book |
| `/settings`, `/settings/style` | `index.html` (showcase) | Config; design reference |

Three of these are *new destinations that already have entry points but no exit*:

- `command-center.html` stages an order and offers `Approve & Submit` — with nowhere for the
  submitted order to go. `/orders` is not a nice-to-have; it is the missing half of an existing
  interaction.
- `vibe-trading.html` has a "Recently built" list of three strategies with no index page behind it.
- `dashboard.html`'s Recent Trades has `VIEW ALL →` pointing at nothing.

### 1.3 What `index.html` should become

**`index.html` should become Today (the dashboard). The showcase content should leave the app.**

Right now `index.html` is a brand-and-design artifact: palette swatches with `data-hex` labels,
three type specimens, five `<details>` "Principles of the Berth", a showroom grid, and a manifesto
card with a compass SVG. It is a *pitch* for the design direction. It is also, currently, the
destination of a link in the top-left corner of every single app page — the most valuable
navigational position in the product points at a mood board.

Disposition:

1. **Showroom grid → deleted.** It is a nav menu wearing a lookbook costume. The rail replaces it.
   (Note it currently says "Five *Surfaces*" above six cards, the sixth of which is a brand card
   linking to `#top`, an anchor that does not exist in the document.)
2. **Palette + Typography + Principles → `/settings/style`,** reachable from Settings, not from
   every page. Keep it: it is genuinely useful as a living token reference for the build team.
   It is not a user destination.
3. **Hero + manifesto → marketing site.** "Where Bloomberg meets a Patek Philippe" belongs on a
   white-label sales page. It is the correct copy for a buyer and the wrong copy for an operator
   who is nine hours into a session.
4. **`← Back to Showroom` → deleted from all five app pages.** It is also, on four pages, the
   **first element in tab order** — the first thing a keyboard user reaches in this product is an
   exit to a design showcase.

### 1.4 Mobile navigation strategy

Today: `hidden lg:flex` on four pages, `hidden md:flex` on calendar. Below the breakpoint the
navigation does not collapse — it is **removed**. There is no menu button, no drawer, no bottom bar.
A phone user who lands on `dashboard.html` cannot reach any other page. `calendar.html` also ships
without a viewport meta tag, so it renders at desktop width and is scaled down.

**Recommendation: bottom tab bar at `< md`, icon rail at `md`, full rail at `lg+`.**

```
< md      [ Today ]  [ Research ]  [ Agents ]  [ Calendar ]  [ More ]
md        56px icon rail, labels on hover/focus
lg+       224px full rail
```

Four tabs plus More is the right cut: Today and Agents are the two surfaces with time-sensitive
content (a pending approval, a risk breach), Research is the most-visited lookup, Calendar is
glanceable. Orders, Positions, Strategies, Settings live under More.

Per-page mobile behavior that must be specified, not left to reflow:

- **Tables → row cards.** The watchlist's six columns (symbol/last/Δ%/volume/mktcap/signal) cannot
  survive 375px. Card shows symbol + last + Δ% + signal pill; volume and market cap move to the
  expanded row. Recent Trades similarly: time + symbol + side + P&L, with qty/price/strategy on tap.
- **The staged-order approval becomes a full-screen sheet,** never a squeezed four-button row.
  This is the one flow where the small screen must get *more* ceremony, not less.
- **The 9×12 monthly returns heatmap does not go to mobile.** It is already `min-w-[640px]` with
  forced horizontal scroll on desktop. On mobile, show annual returns with a "View monthly detail"
  affordance.
- **The month grid becomes the agenda view** (which should be the default everywhere anyway — §2.6).

### 1.5 The eight research tabs

`research-terminal.html` renders eight tabs — Overview, Fundamentals, Technicals, News & Filings,
Transcripts, Insider, Options, Analysts — of which seven are inert.

The important observation is not that seven are dead. It is that **the Overview tab already
contains the content of five of them**: Income Statement (= Fundamentals), Analyst Consensus and
price targets (= Analysts), the news feed with sentiment pills (= News & Filings), Insider Activity
(= Insider), and the price chart with timeframe control (= Technicals). The tab bar and the page
body are two competing organizations of the same material, and the tab bar is the redundant one.

**Recommendation: replace the tab bar with a single scrolling document and a sticky section rail
(scrollspy).**

```
 ┌────────────────────────────────────────────┬──────────────┐
 │  NVDA  482.14 ▲2.41%   [Trade] [Ask] [★]   │  Snapshot    │
 ├────────────────────────────────────────────┤  Chart       │
 │  § Snapshot   (stats strip)                │ ▸Fundamentals│
 │  § Chart                                   │  Ownership   │
 │  § Fundamentals                            │  News        │
 │  § Ownership & Insider                     │  Analysts    │
 │  § News & Filings                          │  Options     │
 │  § Analysts                                │  Transcripts │
 │  § Options                                 │              │
 │  § Transcripts                             │  Your posn.  │
 └────────────────────────────────────────────┴──────────────┘
```

Rationale:

- **Research is comparative and non-linear.** An analyst reading the HSBC upgrade wants to glance at
  the price target distribution without losing the news item. Tabs make that a round trip; a
  scrolling document makes it a scroll.
- **It removes the duplication problem structurally.** There is exactly one Income Statement,
  in one place, and Overview stops being a lossy copy of everything else.
- **It is linkable.** `/research/NVDA#analysts` is shareable. A tab index is not.
- **Scrollspy preserves the wayfinding tabs were providing** — you always know where you are and
  what else exists, which is the one thing tabs do well.

If tabs must be retained for a stakeholder reason, then: cut to four (**Overview / Financials /
Positioning / Documents**), make Overview an *executive summary with jump links* rather than a copy,
and — critically — **never render a tab that cannot be populated**. Render it disabled with the
reason ("Transcripts — no coverage for this security"). Seven tabs that silently do nothing teaches
users that this product's controls are decorative, and that lesson generalizes to the controls that
*aren't*, including `Approve & Submit`.

---

## 2. Per-page information hierarchy

### 2.1 Today (was `dashboard.html`)

**Primary object: the state of the book, and what needs you.**

The single largest type element on the page is `The deck is yours.` at 48px serif — a greeting.
The number a principal actually opens this page for, `$42,837,219.04`, is at 68px but arrives
*second* in reading order, below and after the greeting block. And the thing that most demands
action — the Morning Note, which reports that TSLA is approaching its 6% stop and that a trim is
staged — is the **last element on the page**, below twelve cards.

**Reorder:**

| Rank | Now | Recommended |
|---|---|---|
| 1 | Greeting (48px) + timeframe control | **Book state band**: NLV + today's P&L + risk utilization, one row |
| 2 | NLV hero + P&L + Risk cards | **Attention queue** (new component — see below) |
| 3 | Watchlist | Watchlist |
| 4 | Market Overview (4 sparklines) | Strategies (merged, see below) |
| 5 | Allocation donut | Market Overview — compressed to one strip |
| 6 | Recent Trades (6 rows) | Recent Trades — 3 rows + "View blotter" |
| 7 | Strategy Performance bars | *(merged into 4)* |
| 8 | Best Trade card | *(removed — see §3)* |
| 9 | AI Morning Note | *(dissolved into 2)* |

**The Attention queue is the most important missing component in the product.** Everything a
morning review is *for* currently exists only as three numbered sentences in a prose paragraph at
the bottom of the page. It should be a typed, actionable list:

```
  NEEDS YOU · 3
  ⬤ Approval pending   BUY 2,100 NVDA · $1,005,900 · staged 14:32     → Review
  ▲ Risk               TSLA −5.4% from entry, 6% stop at $233.12      → Enforce / Dismiss
  ◷ Catalyst           NVDA earnings in 3 days · 4.1% of book         → Prepare brief
```

Typed items (Approval / Risk / Catalyst / Drift / Fill), each with an owner, an age, and exactly one
primary action. Empty state — "Nothing needs you. Book is within all limits." — is a feature, not a
gap; it is the whole value proposition of an AI-managed book.

**Demote or merge:**

- **Allocation donut + Strategy Performance bars are the same four rows twice.** Allocation lists
  Momentum / L/S Equity / Vol Carry / Cash; Strategy Performance lists Momentum / L/S Equity /
  Vol Carry / Cash Reserve. Merge into one table: strategy, weight, MTD return, sparkline. One
  object, one module.
- **Market Overview** — four cards, each with a label, a value, a pill, and a 30×100 sparkline, for
  SPX/NASDAQ/DXY/10Y. This is ambient context, not analysis. Compress to a single horizontal strip
  (four value+delta pairs) and put it in the context bar so it is available on every page, which is
  where ambient context belongs.
- **Best Trade card** ("NVDA · 18 Jun · +$184,820 · *Caught the AI guidance lift*") is a trophy.
  It has no decision value on a Tuesday afternoon. Move it to a monthly/quarterly review surface.

**Fix the timeframe control's scope.** The 1D/1W/1M/3M/YTD/1Y/ALL segmented control sits in the
page header implying page-global scope, but the page contains six independently-scoped windows:
"Today's P&L", "Risk & Performance · MTD", the hero sparkline labeled 01 Jul → Today, "Recent
Trades · Last 24h", "Strategy Performance · MTD", "Best trade · MTD". A global control that governs
one chart is worse than no global control. Either it re-scopes every module on the page (and each
module drops its own hardcoded period label), or it moves inside the hero card and is labeled as
belonging to the chart.

### 2.2 Agents / one decision (was `command-center.html`)

**Primary object: the decision. Everything else on the page is evidence for it.**

The structural error here is the most consequential in the product: **the recommendation and the
order it produces are ~800px apart, separated by all the evidence.** The Consensus card
(BUY / 7.4 conviction / 2.4% size / 6% stop / 74% confidence / 3 weeks) is at the top. The Staged
Order (2,100 shares @ $479.00 limit, $1,005,900 notional) is at the bottom. Between them sit the
reasoning chain, five agent cards, and the bull/bear lists. The operator must hold a million-dollar
summary in working memory while scrolling past 800px of justification to reach the button.

**Reorder into two columns — evidence scrolls, decision is sticky:**

```
 ┌──────────────────────────────────────┬─────────────────────────────┐
 │  EVIDENCE  (scrolls)                 │  DECISION  (sticky)         │
 │                                      │                             │
 │  Dissent callout ▲                   │  BUY  NVDA                  │
 │   Risk agent capped this at +1.8%.   │  Conviction 7.4/10          │
 │   The staged order is 2.4%.  [why]   │  ─────────────────          │
 │                                      │  Staged order               │
 │  Reasoning chain (collapsed to last  │   BUY 2,100 @ $479.00 lmt   │
 │   step + "5 steps · 8.2s" expander)  │   $1,005,900 · GTC          │
 │                                      │   Stop $453.21  Tgt $524    │
 │  Agent scores  ●●●●● (strip)         │  ─────────────────          │
 │                                      │  [ Review & approve ]       │
 │  Bull / Bear  (disclosure)           │  [Edit] [Decline] [Defer]   │
 │                                      │                             │
 │  Activity trail → moved to /agents   │  Audit: 5 agents · 14:32:11 │
 └──────────────────────────────────────┴─────────────────────────────┘
```

**Demote:**

- **Five agent score cards → one strip.** Momentum 8.2 / Risk 6.1 / Macro 7.0 / Flow 7.8 /
  Sentiment 6.4, each currently a full card with an avatar, a progress bar, and a serif quote
  ("*I respect the thesis, but the book doesn't*"). Four of the five did not change the outcome.
  The one that did — **Risk, which capped the proposal at +1.8%** — should be promoted out of the
  card set into a **dissent callout**. Surfacing disagreement is the entire reason to show a
  multi-agent system's internals; showing five equally-weighted cards actively hides it.
- **Reasoning chain → collapsed by default** to the final step plus a "5 steps · 8.2s · 4 sources"
  expander. It is an audit artifact. It should be complete and available, not the tallest element
  on the page.
- **Bull vs. Bear lists → disclosure** under the recommendation. Eight bullets that restate what
  the conviction score already summarized.
- **Agent Activity timeline → `/agents` index.** It is cross-decision history, not decision support
  for *this* decision. It also currently has four of five `<details>` entries with **no body** —
  the chevron rotates and nothing appears.

**Fix the consensus bar.** It shows a 5-segment scale (Strong Sell → Strong Buy) with a
left-anchored gradient fill at 74% and a marker reading "▲ you are here · 74" positioned in the
fourth of five flex slots. Confidence (74%) is not a position on a sell↔buy axis, and the marker's
position is not derived from the value. Either plot conviction (7.4/10) as a point on the axis and
show confidence as a separate uncertainty band, or drop the bar. Right now it renders two different
metrics as one, which is worse than showing neither.

**Reframe PAUSE / STEP / REPLAY / Re-deliberate.** These read as media transport controls for a
demo reel. They are, in fact, control over an autonomous system trading real money. Split them:
`Re-deliberate` belongs to *this decision* (put it in the decision column). `Halt all agents` is
global and belongs in the rail, permanently reachable, styled as a safety control. `Step` and
`Replay` are debugging affordances — put them behind a "Developer" / "Audit" toggle rather than
giving them equal weight with the thing that stops the machine.

### 2.3 Strategies (was `vibe-trading.html`)

**Primary object: a strategy, which has a lifecycle — Draft → Backtested → Paper → Live.**

The page is currently composed as a landing page: centered 60px hero ("Tell us the *trade* you have
in mind."), a sub-headline, a 3-row textarea, and eight suggestion chips — all of which occupies
the full viewport before any output. Below the fold sits the actual object: a strategy named
"Momentum-20 · 60d · 6% stop · 2×" with a tear-sheet. The marketing owns the fold; the product is
below it.

The page also renders **two contradictory states simultaneously**: the conversation shows a
thinking indicator and "*Final tear-sheet ready in ~6 seconds*", while the finished tear-sheet is
already rendered to the right.

**Reorder:**

1. **Strategy state header** (new): name, status pill (Draft / Backtested / Paper 12d / Live),
   universe, date range, and the lifecycle action. This gives the page an object. Currently the
   strategy's identity is a `micro` label reading "Strategy Name · auto-generated" *inside* the
   tear-sheet card.
2. **Composer** — collapses from hero to a single-line docked input once a strategy exists.
   Full hero only on the true empty state.
3. **Results** — equity curve + the four KPIs (CAGR / Sharpe / MaxDD / WinRate) side by side with
   the benchmark comparison made explicit, not a footnote (`vs. SPY +10.2%` is currently 10px grey
   under a 24px green number).
4. **Thread** — the dialogue. Valuable as provenance ("*Use the top 20 by 60d return, not market
   cap*" is the reason the strategy is what it is). Keep, but it is secondary to the result.
5. **Monthly heatmap** — collapsed behind "Monthly detail". 108 cells at 10px is the highest
   ink-to-insight ratio in the product.

**Demote:**

- **Eight suggestion chips → empty state only.** They are onboarding scaffolding shown permanently.
- **THREAD / RAW / NARRATIVE toggle → overflow menu.** A three-way view switch for a chat log is a
  power-user affordance sitting at the same visual weight as the strategy title. (Note: `NARRATIVE`
  is marked active while the content rendered is plainly a thread of bubbles.)
- **"Recently built" → promote out.** Three strategies buried at the bottom of the left column,
  as summary-only `<details>` that expand to nothing. This is the `/strategies` index. It is the
  page's object list and it is currently a footnote.

### 2.4 Research (was `research-terminal.html`)

**Primary object: the security. Secondary: your position in it.**

"In your book — 2,400 shares · 4.1% of book · UNREALIZED +$8,212" is currently the third column of
the header at small type. For a fund operator this is the *second most important fact on the page*
and arguably the first: the difference between reading about NVDA and reading about a million
dollars of your own NVDA.

**Reorder:**

1. **Identity + price** (keep — this is correct).
2. **Your position → persistent right rail panel**, not a header column: shares, cost basis, market
   value, unrealized P&L, % of book, stop level, and the actions. It should stay visible as the
   user scrolls through fundamentals and news, because every fact they read is being evaluated
   against it.
3. **Chart**, with the quick-stats strip (Open/High/Low/52wH/52wL/Volume) folded into the chart's
   own header where those six numbers are actually contextual.
4. **Fundamentals** — Key Metrics truncated to five with "All metrics" expanding the remaining five;
   Income Statement truncated to Revenue / Growth / Op. Margin / EPS with the rest disclosed.
5. **News & Filings**.
6. **Analysts**, **Ownership & Insider**, **Options**, **Transcripts**.

**Demote:**

- **Revenue Mix + quarterly bars** into Fundamentals. The quarterly bar chart has four bars and one
  label ($30.4B on the fourth); it is a sparkline drawn at chart size.
- **Insider Activity** into Ownership. Three rows is a summary, not a section.

**Fix three affordance lies on this page:**

- **`+ Watch` / `Trade` / `Ask AI` are styled as a segmented control** (`seg-btn`, with `+ Watch`
  carrying `active`). A segmented control means "pick one of these mutually exclusive modes." These
  are three unrelated actions, and the `active` state makes "+ Watch" read as *already watching*
  while the label says *add*. Use buttons; use a filled star for watched state.
- **The `⌘K` badge is inside a plain text input.** It promises a palette and delivers a textbox.
  Either wire it (§5.1) or remove the badge.
- **The chart draws a static crosshair at a fixed x-position with a price tag.** A crosshair is the
  universal signal of a hover-interactive chart. Drawing one statically teaches the user the chart
  is interactive, then fails.

**Make "Ask Harmony" an actual ask.** It currently renders a question the user never asked
("*What changed in the last 48 hours to justify a $480 handle?*") with a pre-written answer, at the
bottom of the page. Two options, both better: (a) make it a real docked input, pre-scoped to the
current symbol, with the canned answer as the first message; or (b) relabel it honestly as
"Harmony's take on NVDA" and keep it as generated commentary. What it must not be is an AI panel
that looks like an input and isn't.

### 2.5 Positions & Orders (new)

Not currently designed, but both are implied by existing controls (`VIEW ALL →` on Recent Trades;
`Approve & Submit` with no landing place). Minimum viable:

- **Positions**: symbol, qty, cost basis, mark, unrealized, % of book, strategy, stop, days held.
  Sortable, with the single-name cap (6.5%, per the risk agent) rendered as a threshold on the
  % column so breaches are visible without arithmetic.
- **Orders**: staged / pending approval / working / filled / cancelled / rejected, with the audit
  trail per order (which agents, which scores, which human approved, at what time, against what
  displayed numbers).

### 2.6 Calendar

**Primary object: catalysts that affect your book — not the month.**

This page has the most severe hierarchy inversion in the set. The month grid consumes the majority
of the page and can display at most two 8px event chips per `aspect-square` cell. It shows
July 2026. Its sibling pages state the current time as 25 Jul 2026, 14:32 EST — and **the grid has
no today marker.** The user cannot locate themselves in their own calendar.

The same four events are then rendered **three times**: as chips in the grid, as "Critical
Catalysts" cards, and as an "Earnings Watchlist" list. Three renderings, three visual languages,
zero of them stating your exposure.

**Reorder:**

1. **Agenda, default view, next 10 days, filtered to "In my book."** This is the answer to the
   question the page exists to answer. The Day/Week/Month/Quarter toggle keeps Month as an option,
   not a default.
2. Each agenda row carries: date/time, event, category, **your exposure**, the AI's expectation,
   and one action.

```
  Tue 28 Jul  08:30  ⬤ EARNINGS   NVDA Q2 FY27
                                  Your position 4.1% · $1.16M · stop $453
                                  Est. EPS $0.81 · Rev $28.7B · implied move ±7.2%
                                  Harmony: reduce to 2.5% before the print
                                  [ Prepare brief ]  [ Set guardrail ]  [ Dismiss ]
```

3. **Merge Critical Catalysts + Earnings Watchlist into one list** with a severity column. Two cards
   showing the same four events with different severity vocabularies ("High/Medium" vs.
   rose/gold/amber card treatments) is not two views, it is a contradiction.
4. Month grid demoted to a secondary view, with a today marker, a `+n more` affordance per day, and
   chip colors that **map exactly to the six filter chips** (All / Earnings / Economic / Fed /
   Ex-Dividend / Strategy Milestone).

**The color system here is currently incoherent and must be rebuilt around the filters.** Earnings
events are rendered in four different colors: NVDA (Jul 28) rose-700, TSLA (Jul 23) emerald-700,
AAPL·MSFT (Jul 30) amber-700, AMD (Jul 31) emerald-700. In the Earnings Watchlist, the impact label
"High" is rose-700 for Nvidia and emerald-700 for Microsoft — the same value in two colors. There
is no legend. Colour is currently decoration that *looks* like encoding, which is the single most
misleading thing a data UI can do.

**Close the loop after the event.** Post-print, the calendar item should become a result — "NVDA
beat by $0.04, +4.1% after hours; your position +$47,000; guardrail not triggered." A calendar that
only looks forward is a to-do list. A calendar that records outcomes is a feedback system, and this
product's premise is that the AI learns.

---

## 3. Cognitive load reductions

### 3.1 The decorative/informational inversion — quantified

This is the core visual-hierarchy defect, and it is measurable.

On `dashboard.html`, the informational label class `.micro` (10px, uppercase, 0.22em tracking,
`--ink-2`) is used **18 times**. It carries the labels that tell you what you are looking at:
"Watchlist · 22 names", "Market Overview", "Allocation by Strategy", "Recent Trades · Last 24h",
"Strategy Performance · MTD".

Directly beneath each of those 10px labels sits a **24px Cormorant Garamond heading** carrying a
nickname: **"Today's *field*"**, **"The *tide*"**, **"By *deck*"**, **"The *log*"**, **"By *hand*"**.

The informational content is at 10px. The decorative content is at 24px, in the `<h2>` slot. This
repeats across the product: `command-center.html` has "How the system *thought*" and "The *trail*";
`research-terminal.html` has "The *vitals*", "The *earnings*", "The *house* view", "The *dispatch*",
"The *hand*", "NVDA · the *chart*"; `vibe-trading.html` has "The *dialogue*" and "The *tear-sheet*".

Across the four app pages: **72 uses of the 10px `.micro` label**, and roughly **fifteen 24px serif
nicknames** occupying the heading position above them.

The nickname namespace also collides: **"By *deck*"** is used on `dashboard.html` for *Allocation
by Strategy* and on `research-terminal.html` for *Revenue Mix by Segment* — two unrelated concepts,
one name.

**Recommendation: delete the nicknames — do not demote them.** Promote the descriptor into the
heading slot at 16px semibold. "Watchlist · 22 names" *is* the heading. The serif voice is preserved
where it earns its keep: the hero numbers (`$42,837,219.04`), the recommendation verdict (`BUY`),
the ticker symbol. That is where "money is shown, not screamed" (Principle I) actually cashes out.

### 3.2 Remove

| Element | Count | Why |
|---|---|---|
| `.corner` marks (4 divs per card) | **60 across the set**, 8 per app page | Pure ornament. Draws the eye to card *edges* — the least informative pixels in a card. |
| `.grain` fixed overlay | 5 pages | A full-viewport layer at 3.5% opacity sitting on top of 10px type at 0.22em tracking. It costs contrast on the smallest, hardest-working text in the product. |
| Serif nicknames as `<h2>` | ~15 | §3.1 |
| Footer chrome | every page | "Direction A · Billionaire Yacht", "v 0.1 · pre-production", "Natural Language → Backtest → Trade". Internal project metadata rendered in the product. → Settings ▸ About. |
| `← Back to Showroom` | 5 pages | §1.3. First in tab order. |
| Best Trade card | dashboard | Trophy, not decision support. |
| Suggestion chips (8) | vibe-trading | Empty state only. |
| `index.html` showcase sections | index | → `/settings/style` |
| Dead CSS: `.typewriter`, `.candle`, `.spark-bar`, `.glow`, `.accent-line`, `.shimmer`, `.compass` | — | Defined, never applied. |

**Racing stripes need one rule, not three.** The same gold gradient currently does three unrelated
jobs at three weights: 2px under every page header, 2px above every footer, and 1px (`.stripe-thin`)
as an in-card divider — used 30+ times. When a single visual device means "top of app", "bottom of
app", and "next field", it means nothing. Keep it for exactly one: the app frame, once per page.
In-card separation is whitespace's job.

### 3.3 Merge

- Allocation donut **+** Strategy Performance bars → one Strategies table (dashboard).
- Critical Catalysts **+** Earnings Watchlist **+** grid chips → one catalyst list (calendar).
- Overview tab **+** seven tabs → one scroll document (research).
- Consensus card **+** Staged Order → one decision panel (agents).
- Dashboard search field **+** global search — currently two visually identical search inputs
  (`focus-ring` + magnifier + placeholder) with different scopes: one filters a table, one implies
  global. Differentiate visually (§5.2).

### 3.4 Defer (progressive disclosure)

| Content | Show by default | Behind disclosure |
|---|---|---|
| Reasoning chain (5 steps) | Final step + "5 steps · 8.2s" | Full chain |
| Monthly returns heatmap (108 cells) | Annual returns row | Monthly detail |
| Key Metrics (10 rows) | 5 | All metrics |
| Income Statement (9 rows) | 4 | Full statement |
| Bull / Bear (8 bullets) | Conviction score | Full cases |
| Agent scores (5 cards) | Strip + the dissent | Per-agent detail |
| Watchlist (22 names) | 7 + "Show all 22" | Full table |

Note that the watchlist header already says "22 names" while rendering 7, with no expander and no
pagination — while Recent Trades, on the same page, does have `VIEW ALL →`. Same problem, two
different answers, on one screen.

### 3.5 Contrast (blocking, not cosmetic)

The accent color fails at the sizes it is used.

| Pair | Ratio | Verdict |
|---|---|---|
| `--gold` #C8A45C on `--bg` #FAF8F3 | **2.2 : 1** | Fails AA text (4.5:1) **and** fails non-text/UI (3:1) |
| `--gold-deep` #8B7437 on `--bg` | **4.25 : 1** | Fails AA normal text; passes large text only |
| `--ink-2` #6B6358 on `--bg` | 5.6 : 1 | Passes — but this is the 10px `.micro` color, under `.grain` |
| `text-warm-3` #A39680 on `--bg` (calendar) | 2.7 : 1 | Fails; and it is rendered at `opacity-40` (≈1.4:1) |
| `--gain` / `--loss` | 5.9 / 7.9 : 1 | Pass |

Gold at 2.2:1 is currently carrying: the active tab underline, the `⌘K` badge border, the active
segmented-control border, progress and consensus bar fills, and the calendar's `gold-accent` event
chips. **These are state indicators.** A state indicator that fails 3:1 is not a state indicator.

Fix at the token layer, not per-instance: introduce `--gold-ui` (a darkened gold ≥3:1 for
borders/indicators) and `--gold-text` (≥4.5:1 for text), and keep `--gold` for large display type
and decorative fills only. Gain/loss are fine and already carry redundant sign/glyph encoding —
except on the calendar chips, which are colour-only with no legend.

---

## 4. Workflow optimization

### 4.1 Journey A — Morning review → act on an AI recommendation

**Current path, traced literally:**

1. Land on `dashboard.html`. Read greeting.
2. Scroll past NLV, P&L, Risk, Watchlist, Market Overview, Allocation, Recent Trades, Strategy
   Performance, Best Trade — twelve cards — to reach the AI Morning Note.
3. The note reports three things: NVDA sized correctly; **TSLA approaching the 6% stop**; **BTC vol
   carry above target, "Trim suggestion staged in the Command Center."**
4. Click `Open Command Center`.
5. Arrive at a page staging a **BUY on NVDA**. The BTC trim is not there. Neither is TSLA.
6. There is no decision list, no history, no way to find the trim that was just promised.
7. Scroll ~800px past the reasoning chain and five agent cards to reach the staged order.
8. Click `Approve & Submit` — one click, $1,005,900, no confirmation.
9. Nothing happens next. There is no orders view, no fill notification, no state change.

**Named friction:**

| # | Friction | Fix |
|---|---|---|
| F1 | The attention queue is prose at the bottom of the page | Typed Attention queue at the top of Today (§2.1) |
| F2 | Handoff is a page-level link; context is dropped | Deep link to `/agents/decisions/:id` |
| F3 | Agents surface holds exactly one decision, no queue | `/agents` index with pending / recent decisions |
| F4 | Recommendation and order are 800px apart | Sticky decision column (§2.2) |
| F5 | Approve is one click on seven figures | Approval flow, below |
| F6 | No post-approval destination | `/orders` blotter |
| F7 | The dissent that changed the order is buried as card #2 of 5 | Dissent callout |

**The order-approval safety flow (specified):**

The current control row is: `Approve & Submit` (`flex-1` — the widest element, saturated green
gradient, drop shadow), then `Edit`, `Decline`, and a ghost `Defer to Close`. **The irreversible
action is the visually easiest one to hit,** and the safe action (Decline) is the quietest.

1. **Rebalance the control row.** All four actions at equal size. Approve is primary but not
   oversized; Decline is a peer, not a whisper. The button that spends a million dollars should not
   also be the button your cursor lands on by default.
2. **`Approve & Submit` opens a review sheet — it does not submit.** Rename it `Review & approve`.
   Nothing in this product should submit an order from the same click that opened the summary.
3. **The sheet restates the order in plain language and shows the diff:**
   ```
   Buy 2,100 NVDA at limit $479.00 — $1,005,900

                     before      after
   NVDA exposure     4.1%     →  6.5%    ← at your single-name cap
   Cash              $3.12M   →  $2.12M
   Portfolio VaR     $2.40M   →  $2.44M  (+0.18%)
   Gross             ...      →  ...
   ```
   The current UI shows eight order fields (Side/Qty/Limit/Notional/Type/Stop/Target/R:R). It never
   shows the *consequence*. The consequence is the only thing the operator is actually approving.
4. **Surface unresolved conflicts in the sheet, blocking.** On the current screen, the risk agent's
   step reads "*Proposal capped at +1.8%*" while the consensus pill reads "*Size · 2.4% of book*"
   and the order is sized to 2,100 shares. Three numbers, one position. The sheet must state which
   one is being submitted and why the cap was or wasn't applied. Discovering a size contradiction
   after the fill is a post-mortem; discovering it in the sheet is a save.
5. **Scale the confirmation gesture to notional.** Below a configurable threshold: single confirm.
   Above it: type the ticker, or hold-to-confirm. **Never a password prompt** — that is
   authentication cosplay, it trains credential entry into a routine flow, and it does not
   demonstrate intent about *this* order.
6. **Two-key mode for institutional accounts.** Above a threshold, a second named approver is
   required; the order rests in `Pending second approval` in the blotter with both identities on it.
7. **Undo window.** After confirm, the order enters a 5–10 second cancellable state with a
   persistent toast: `Submitting BUY 2,100 NVDA — Cancel (7s)`. This is the highest-value safety
   affordance per unit of friction in the entire flow: it costs the operator nothing on the 99% of
   orders they meant to send, and saves the 1%. It is strictly better than adding a second modal.
8. **Immutable audit record on every order:** agent roster and scores at decision time, the human
   approver, timestamps, the numbers displayed on screen at approval, and any overridden
   constraint. Non-negotiable on a trading platform.
9. **`Defer to Close` must state its consequence.** Does the system re-deliberate and re-stage at
   the close, or auto-submit? An action whose outcome is unstated is not a safe action. Label it
   `Defer — re-evaluate at close`.
10. **Global halt is always reachable.** Move it to the rail (§1.1). It must not require being on
    the Agents page, and it must not sit in a row with `Step` and `Replay`.

### 4.2 Journey B — Research a ticker → backtest a thesis

**Current path:**

1. There is no way to reach research for a chosen ticker. The watchlist rows on `dashboard.html`
   are not links. The dashboard search filters nothing. The `⌘K` badge on
   `research-terminal.html` is a static span. Navigating to Research always lands on **hardcoded
   NVDA**.
2. Read the page. The "Ask Harmony" panel concludes: "*Risk-reward remains favorable on a 3-week
   horizon.*"
3. Click `Backtest a thesis` → `vibe-trading.html`.
4. Arrive at a page pre-filled with an unrelated hardcoded prompt about the top 20 S&P names.
   **The symbol, the thesis, the horizon, and the AI's own conclusion are all discarded in transit.**

**Fixes:**

- **Every symbol anywhere in the product is a link to `/research/:symbol`.** Watchlist rows, Recent
  Trades rows, calendar chips, agent decision subjects, order rows, position rows. This is the
  single highest-leverage change for making the product feel like a workspace: it turns ~40 static
  strings into navigation.
- **`⌘K` resolves symbols first** (§5.1), and the current-subject context follows you (§5.5).
- **"Backtest this thesis" carries a payload.** Symbol, horizon (3 weeks), the stated thesis text,
  and the stop implied by the analysis — arriving in the composer as a pre-filled draft with a
  provenance chip: `From: NVDA research · 25 Jul 14:32`. Offer a universe chip: `Just NVDA` /
  `NVDA + peers` / `S&P 500`.
- **`Send to Command Center` must create a real object.** Today it is a button with no destination.
  It should create a decision, place it in the `/agents` queue, and carry a back-link to the
  strategy that produced it — so the round trip Research → Strategy → Decision → Order → Fill is a
  traceable chain. That chain *is* the product. Right now it is four disconnected pages.

### 4.3 Journey C — Monitor calendar → prepare for a catalyst

**Current path:**

1. Open `calendar.html`. Different brand ("Harmony Capital"), different avatar ("DY"), different nav
   label ("AI Centre"), different card language. The user's first reaction is *did I leave the app.*
2. See July 2026. No today marker. Locate 28 July manually.
3. Find `NVDA ⚡` as an 8px rose chip. It is not a link. It tells you nothing about your exposure.
4. Scroll to Critical Catalysts: NVDA Q2 FY27, EPS est $0.81, "Watch For: data center revenue
   guidance." Still no exposure, still no action.
5. Scroll to Earnings Watchlist: NVDA again, third rendering, `High` in rose.
6. There is no action anywhere on the page. The journey ends in reading.

**Fixes:**

- **Unify the design language first** (P0 — §6). Nothing else on this page matters while it reads
  as a different product.
- **Agenda-first, exposure-bearing rows** (§2.6).
- **One action per catalyst,** and make them real:
  - `Prepare brief` → spawns a Command Center deliberation **scoped to the event**, producing a
    pre-earnings position recommendation. This is the killer feature the current page gestures at
    and does not deliver.
  - `Set guardrail` → a temporary rule ("trim to 2.5% if we're above 5% at T−1", "no new adds until
    after the print") that **auto-expires after the event**. Expiring rules are what makes a
    guardrail safe to set casually.
  - `Add to Today` → pins the catalyst into the Attention queue.
- **Colour = category, with a legend, matching the six filter chips exactly.**
- **Close the loop post-event** (§2.6).

---

## 5. Global patterns

### 5.1 Command palette (⌘K) — scope and rules

The `⌘K` badge already exists in `research-terminal.html`'s header and does nothing. Wire it, and
put it in the rail so it is present on every page.

**Result ranking:**

1. **Symbols** — `NVDA` → open research. Prefix-match ticker, then company name. Always rank first;
   it is the most frequent intent in this product by a wide margin.
2. **Navigation** — `Today`, `Orders`, `Calendar`. Fuzzy.
3. **Actions** — `Stage an order`, `New strategy`, `Halt all agents`, `Approve pending order`,
   `Set a guardrail`.
4. **Objects** — strategies by name ("Momentum-20"), decisions by subject, orders by id.
5. **Ask** — free text falls through to the AI with the current page and subject as context.

**Rules:**

- Opens over any page; never navigates away to open.
- **Inherits the current subject** and shows it: `⌘K  ▸ in NVDA`. Scoped actions ("Backtest a
  thesis") then mean something without further input.
- `Enter` = primary action. `⌘Enter` = open in a new tab/split.
- Empty state shows recents — recently viewed symbols, recent strategies, pending decisions.
- **The palette never executes a destructive action directly.** `Approve pending order` navigates
  to the review sheet. It does not approve. A fuzzy-matched keystroke must never be one Enter away
  from a market order.

### 5.2 Search behavior — two kinds, visually distinct

The product currently has two search inputs that look identical (`focus-ring`, magnifier icon,
`text-xs` placeholder) with different scopes: the dashboard watchlist field ("Search ticker,
name…") filters a table in place; the research header field ("Symbol, name, theme…") carries a
`⌘K` badge and implies global reach.

Rule: **filters and search are different components and must not share a shape.**

- **Filter** — inline, scoped to the adjacent table, instant, no results panel, has a clear-`×`,
  and shows a result count ("7 of 22"). Placeholder begins with "Filter".
- **Search** — global, `⌘K`-branded, opens the palette overlay, returns typed results across
  objects. There is exactly one, and it lives in the rail.

### 5.3 Empty, loading, error, stale, partial

Zero of these states exist anywhere in the current build. Every screen shows one state: fully
loaded, fully populated, everything nominal. For a product whose entire surface is live market data
and asynchronous agents, this is the largest gap after navigation.

**Loading —** skeletons that preserve numeric layout using tabular-figure placeholders. A number's
position must not shift when it arrives; on a dense financial table, layout shift *is* a misread.
Never a spinner over a table.

**Stale — this is the one that matters most here and does not exist at all.** Four pages render
`14:32 EST` as a *static string*. That is a timestamp, not a freshness indicator. Required:

- Connection state in the rail: `Live` / `Delayed 15m` / `Reconnecting` / `Stale since 14:28`.
- When data is stale, **desaturate the numerals** rather than continuing to render confident,
  wrong prices. A green `+2.41%` that stopped updating four minutes ago is worse than a grey one.
- Per-module age where modules update on different cadences (the AI Morning Note is timestamped
  14:30; the price data claims 14:32; the agent chain ran 14:32:03–14:32:11 — three cadences,
  presented identically).

**Error — three distinct classes, and only one may block:**

| Class | Example | Behavior |
|---|---|---|
| Data feed | Market data unreachable | Numbers grey + age; page remains usable |
| Agent | Sentiment agent timed out | Decision renders as **provisional**, not approvable at full confidence |
| Action | Broker rejected the order | Blocking, with the broker's reason verbatim and a retry path |

**Empty —** `/strategies` with none; watchlist with none; calendar with no catalysts this week
(a genuinely good state, phrase it as one); **research for a symbol with no analyst coverage** —
which is the honest version of today's dead Analysts tab; agents idle ("No decisions pending. Last
deliberation 11:04.").

**Partial —** `command-center.html` already has a good partial state: the sentiment agent step with
the thinking dots and "*in progress · 2.1s elapsed*". Generalize it, and add the rule that follows
from it: **a decision with 4 of 5 agents reported must not be approvable at full confidence** — it
either blocks or states explicitly that it is being approved without sentiment input. The current
page shows an in-progress agent *and* a finished consensus *and* an approvable order simultaneously.

### 5.4 Keyboard model

| Key | Action |
|---|---|
| `⌘K` | Command palette |
| `/` | Focus the filter on the current view |
| `g` then `t p o a s r c` | Go to Today / Positions / Orders / Agents / Strategies / Research / Calendar |
| `j` `k` | Row navigation in any table; `Enter` opens |
| `Esc` | Close topmost layer (sheet → palette → drawer) |
| `?` | Shortcut reference |

**Semantics that must come with it:**

- Every `seg-btn` group (dashboard timeframes, research timeframes, vibe view modes, calendar
  Day/Week/Month/Quarter) becomes a proper radiogroup or tablist with arrow-key traversal and a
  single tab stop. Today they are unlabeled `<button>`s with a CSS-only `.active` class and no
  state exposed to assistive technology.
- Research tabs are `<div class="tab">` — not focusable, not operable by keyboard at all.
- Calendar day cells are `<div>`s; the "clickable" earnings watchlist rows are `<div>`s with
  `cursor: pointer`.
- Tab order must not begin with `← Back to Showroom` (it currently does on four pages).
- The `.focus-ring` treatment exists but is applied only to two search fields. It needs to be
  global, and it must clear 3:1 against cream — the current gold-based ring does not (§3.5).

### 5.5 Cross-page ticker context

**Introduce a single "current subject" that persists across the app and is encoded in the URL.**

Today the subject is hardcoded in two places (`command-center.html`'s `Subject NVDA · $482.14` and
the entirety of `research-terminal.html`) and dropped entirely on every navigation.

Rules:

- **Set by:** opening a symbol, `⌘K`, or selecting a row anywhere.
- **Shown in:** the context bar, with price, day change, and your exposure.
- **Consumed by every page that can be scoped:** Research shows it; Calendar filters to its events;
  Strategies filters to strategies holding it; Agents shows decisions about it; Orders filters to it.
  Pages that cannot be scoped simply ignore it — but the chip stays visible so the user never
  wonders whether context survived.
- **Clearable,** explicitly, via an `×` on the chip.
- **In the URL.** `/research/NVDA`, `/calendar?subject=NVDA`, `/agents/decisions/8814`. Nothing in
  the current build is addressable, which means no screen in this product can be sent to a
  colleague, bookmarked, or deep-linked from an alert. For a platform whose core loop is "the system
  found something, come look" — that is a functional gap, not an engineering detail.

### 5.6 Theming and the token layer

The design system is *described* as tokenized — `index.html` documents ten named colors and every
page declares a `:root` block — but the pages do not use it. Across the five styled pages there are
**515 hardcoded hex values in Tailwind arbitrary-value syntax** (`text-[#6B6358]`, `border-[#E8DCC0]`)
and **189 inline `style=` attributes** (112 of them in `vibe-trading.html` alone, mostly the
heatmap's per-cell `background: rgba(...)`).

Two consequences:

1. **A theme change is a find-and-replace across 700+ sites,** not a token swap. The contrast fixes
   in §3.5 are individually trivial and collectively unshippable in the current structure.
2. **`calendar.html` doesn't use the tokens at all** — it uses Tailwind's stock `stone`, `rose`,
   `emerald`, `amber`, `zinc` scales. That is *why* it reads as a different product. The visual
   drift is a symptom; the missing token discipline is the cause.

**Recommendations:**

- Move to semantic tokens (`--surface`, `--surface-raised`, `--ink`, `--ink-muted`, `--accent`,
  `--accent-ui`, `--gain`, `--loss`, `--border`) and forbid raw hex in markup. Every colour in
  every page resolves through the token layer.
- **Ship a dark theme (light / dark / system).** Not for parity — for this audience specifically.
  Trading desks run dark, sessions run eight-plus hours, and this palette's smallest, most
  frequently-read type (10px `.micro` at 0.22em tracking, under a grain overlay) is the most
  fatiguing element in the product. The cream identity should be the *day* expression of the brand,
  not the only one. With semantic tokens this is a variable swap; without them it is a rewrite,
  which is the practical argument for doing the token work first.
- **Add a density control (Comfortable / Compact).** The current 24px card padding and 14–16px radii
  express exactly one density. A Bloomberg-adjacent user will want compact table rows and tighter
  card padding; a principal doing a morning glance wants comfortable. One toggle, two spacing scales.

---

## 6. Prioritized recommendations

### P0 — Nothing else is safe or coherent until these land

| # | Recommendation | Rationale |
|---|---|---|
| 1 | **Unify `calendar.html` into the design system** — tokens, "Harmony OS" not "Harmony Capital", avatar "D" not "DY", nav label "Command" not "AI Centre", add `viewport` meta and `lang` | One page in a different visual language destroys trust in the whole product; the missing viewport tag also makes it the only page that is actively broken on mobile |
| 2 | **Delete `← Back to Showroom` from all five app pages; make Today the root; move the showcase to `/settings/style`** | The most valuable navigational position in the product, and the first stop in tab order, currently points at a mood board |
| 3 | **Build the app shell: persistent rail + context bar, one component, every page** | Five pages currently share zero navigational chrome; every page re-implements the header differently |
| 4 | **Mobile navigation** | Below `lg` there is no navigation of any kind — the product is unusable on a phone, not merely degraded |
| 5 | **Order approval safety flow: review sheet with exposure diff, conflict surfacing, notional-scaled confirmation, undo window, audit record** | A single unconfirmed click currently submits a $1,005,900 market order, with the widest and most saturated button on the screen |
| 6 | **Adjacency fix on Agents: recommendation + staged order in one sticky decision panel** | The summary you approve on and the order you approve are 800px apart, separated by their own justification |
| 7 | **Global halt control in the rail** | The stop-the-machine control currently lives on one page, in a row with `Step` and `Replay`, styled as a media transport |

### P1 — Turns six screens into one workspace

| # | Recommendation | Rationale |
|---|---|---|
| 8 | **Global `⌘K` resolving symbols → pages → actions → objects; every symbol becomes a link** | Turns ~40 static strings into navigation; the `⌘K` affordance is already drawn and inert |
| 9 | **Cross-page current subject + URLs that encode state** | Nothing in the product is addressable, shareable, or bookmarkable today |
| 10 | **Attention queue at the top of Today; dissolve the bottom Morning Note into it** | The only actionable content on the dashboard is prose, twelve cards down |
| 11 | **`/orders` blotter** | `Approve & Submit` currently has no destination — the flow ends mid-air |
| 12 | **`/agents` decision index** | The Agents surface holds exactly one decision, with no queue and no history; the dashboard already promises a trim that lives nowhere |
| 13 | **Research: collapse 8 tabs into one scroll document with a scrollspy rail; never render a dead tab** | Overview already duplicates 5 of the 8 tabs; 7 inert controls teach users that this product's controls are decorative |
| 14 | **Calendar: agenda-first, exposure column, one action per catalyst, colours matching the filters** | The page currently renders four events three times, in four uncorrelated colours, with no today marker and no action |
| 15 | **Loading / stale / error / empty / partial state system — especially freshness on every live number** | Zero of these exist; four pages render a static `14:32 EST` as if it were a freshness indicator |
| 16 | **Strategies as objects with a lifecycle header and a `/strategies` index; hero collapses after first use** | The page's object list is currently three empty `<details>` at the bottom of a column |
| 17 | **Contrast remediation at the token layer (`--gold-ui`, `--gold-text`)** | Gold at 2.2:1 currently carries active-tab, active-segment, and progress-bar state |

### P2 — Density, polish, and rigour

| # | Recommendation | Rationale |
|---|---|---|
| 18 | **Strip the decorative layer**: 60 corner marks, the grain overlay, ~15 serif nicknames in `<h2>` slots, footer chrome, dead CSS | The informational label is at 10px and the decorative nickname is at 24px — the hierarchy is inverted by design |
| 19 | **Merge redundant modules**: allocation + strategy performance; catalysts + earnings watchlist; consensus + staged order | Same data, rendered two or three times, in two or three visual languages |
| 20 | **Progressive disclosure** on the reasoning chain, monthly heatmap, key metrics, income statement, bull/bear, watchlist | Recovers roughly a third of the vertical on the two densest pages without losing a single data point |
| 21 | **Keyboard model + ARIA on all segmented controls, tabs, and table rows** | Research tabs are `<div>`s; every segmented control is a CSS `.active` class with no exposed state |
| 22 | **Derive every displayed number from one source** | See Appendix A — the current build has at least eight visible self-contradictions |
| 23 | **Semantic token layer; light / dark / system theme** | 515 hardcoded hexes + 189 inline styles make theming and the contrast fixes structurally impossible today |
| 24 | **Density control (Comfortable / Compact)** | One fixed density serves neither the glancing principal nor the terminal-native operator |
| 25 | **Racing stripe: one meaning, one placement** | The same gold gradient currently means "top of app", "bottom of app", and "next field" |

---

## Appendix A — Data-integrity defects (evidence for P2 #22)

These are visible on screen today and each one is a credibility hit on a platform whose premise is
analytical rigour. They are listed not as bugs but as a design argument: **every number rendered
must be derived from one source of truth, never authored alongside its inputs.**

| Where | Contradiction |
|---|---|
| `command-center.html` | Risk agent step: "*Proposal capped at +1.8%*". Consensus pill: "*Size · 2.4% of book*". Order: 2,100 shares. Three sizes, one position. |
| `command-center.html` | Order fields imply R/R of 1.74 : 1 (entry $479.00, stop $453.21, target $524.00). The `R/R` field reads **2.0 : 1**. |
| `command-center.html` | Header reads "*11 steps · 8.2s total · 4 data sources*". Five steps are rendered. |
| `command-center.html` | Five agent scores (8.2, 6.1, 7.0, 7.8, 6.4) mean **7.1**. The consensus reads "*Weighted average across all 5 agents: BUY 7.4/10*" with no weights shown. |
| `command-center.html` | Conviction 7.4/10 and Confidence 74% are two different metrics rendered as one bar. |
| `dashboard.html` → `command-center.html` | The Morning Note states a *trim* is staged in the Command Center. The Command Center stages a *buy*. |
| `dashboard.html` | Watchlist header: "*22 names*". Seven rows, no expander, no pagination. |
| `vibe-trading.html` | Character counter reads "187 chars"; the textarea contains ~200. |
| `vibe-trading.html` | The thread shows a live thinking state and "*ready in ~6 seconds*" while the completed tear-sheet is already rendered beside it. |
| `calendar.html` | FOMC appears on both 21 July and 29 July (8 days apart). CPI appears on both 9 July ("CPI Data") and 14 July ("CPI"). |
| `calendar.html` | Earnings events rendered in four colours (rose / emerald / amber); "High" impact rendered in two colours; no legend. |
| `calendar.html` | Shows July 2026 with no today marker, while sibling pages state the current time as 25 Jul 2026 14:32 EST. |
| `index.html` | "Five *Surfaces*" above six cards; the sixth links to `#top`, an anchor that does not exist. |
| `command-center.html`, `vibe-trading.html`, `index.html` | Thirteen `<details>` accordions with no body — the chevron rotates and nothing is revealed. |

---

*Prepared by: ArchitectUX — UX architecture and interaction design*
*Status: recommendations only; no implementation performed*
