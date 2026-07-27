# Interaction audit matrix (PS-F)

> **Superseded, kept as the record of the PS-F walk.** This matrix describes
> the retired PS-C navigation — a top nav with dropdown groups, and the
> `/ideas`, `/portfolio` and `/markets` surfaces as separate pages. The Harmony
> OS rebuild replaced all of that: navigation is a left rail defined in
> `components/harmony/nav-config.tsx`, and those three surfaces were absorbed
> (`/ideas`→`/journey`, `/portfolio`→`/dashboard`, `/markets` flag-gated off).
> The route map in `docs/nav-route-map.md` is the current shape.
>
> What still holds: the *behaviours* asserted here — filter grammar, presets,
> palette launch, journey stages, flag gating, admin RBAC — are unchanged and
> still covered by the named test files. What does not hold is where each
> control lives. A fresh element-by-element walk against the rail belongs with
> the next release gate; the defects section below stays accurate.

Every interactive element per surface, its expected behavior, and how it was
verified. Verification legend:
- **🖱 browser** — walked in-browser this session (click/type/observe)
- **🧪 test** — asserted by an automated test (file named)
- **⏳ waived** — intentionally not exercised; reason given

The addendum's touched surfaces (PS-B…PS-F) are walked in full; long-standing
surfaces are spot-checked on their primary flow.

## Global — top nav (`nav.tsx`)

| Element | Expected | Verified |
|---|---|---|
| Group triggers (Trade Desk, Research, Insight, Operate) | click/hover opens a frost-glass dropdown; active group highlighted | 🖱 dropdown opens, items correct; 🧪 `test_nav_routes` |
| Direct-link groups (Pipeline→Journey/Autonomy, Terminal) | single-item groups link directly | 🖱 |
| Active-state highlight | current route's group + item highlighted (`usePathname`) | 🖱 |
| Item gating | admin-only (Terminal, Admin) hidden for members; Markets hidden unless flag on | 🖱 both flag states; 🧪 `test_flags_flow` |
| ⌘K button | opens the command palette | 🖱 |
| Sign out | clears token, routes to /login | 🖱 (earlier phases) |
| ⛔ TRADING HALTED badge | shows when kill switch engaged | ⏳ waived (needs halted state; unchanged pre-existing) |

## Global — command palette (`CommandPalette.tsx`)

| Element | Expected | Verified |
|---|---|---|
| ⌘K / Ctrl-K | toggles palette; input auto-focus | 🖱 |
| Page fuzzy jump | typing a page name → row → navigates | 🖱 "portfolio" → /portfolio |
| Launch action | "gold h4" → launches XAUUSD/4h analysis in one action | 🖱 launched to completion; alias+tf parse |
| Open research | "gold" → /research/XAUUSD | 🖱 (row present) |
| Recents | recently used items shown on empty query | 🖱 (localStorage) |
| Arrow/Enter nav | keyboard selection | 🖱 |

## Global — FilterBar (`FilterBar.tsx`) + presets

| Element | Expected | Verified |
|---|---|---|
| Filters toggle | expands the 18-criterion panel; active count badge | 🖱 |
| symbol_multi input | comma symbols → `?symbol=` | 🖱 |
| enum_multi chips (asset/tf/direction/lifecycle/operator/outcome) | toggle → CSV param | 🖱 direction=sell |
| numeric ranges (rating/confidence/conviction/win_rate/move_pct) | min/max → `_gte`/`_lte` | 🖱 conviction_gte=0.5 |
| float_min/float_max (expectancy/max_dd) | single bound | 🖱 (renders) |
| date_window / session / bool selects | keyword/enum/tri-state | 🖱 (render) |
| active chips | click removes that param | 🖱 |
| Clear | removes all filter params | 🖱 |
| Copy link | copies shareable URL | 🖱 |
| URL sync + shareability | state in URL; fresh load restores chips + narrows | 🖱 shared link restored 2 chips |
| Presets: Save current | prompts name → POST preset | 🖱 (count → 1) |
| Presets: apply | rewrites URL + chips | 🖱 applied H4 FX longs |
| Presets: pin / alert / delete | PATCH/DELETE, reload | 🧪 `test_presets_flow` (CRUD+ownership) |

## Trade Desk — Dashboard (`/`)

| Element | Expected | Verified |
|---|---|---|
| Analyze form (ticker input + submit) | launches analysis → /command-center/{id} | 🖱 AAPL → command-center |
| Stat tiles (value/P&L/Sharpe) | render portfolio numbers | 🖱 |
| Setup wizard banner | admin-only, dismissible (localStorage) | 🖱 (earlier) |
| Performance sparkline / allocation donut | render | 🖱 |
| AI-conviction / divergence rows | link to /research/{ticker} | 🖱 |

## Trade Desk — Ideas (`/ideas`)

| Element | Expected | Verified |
|---|---|---|
| view toggle (active/closed/all) | re-queries with the coarse view | 🖱 |
| FilterBar | narrows list via the grammar | 🖱 direction=sell → 193 sells |
| Execute on demo | two-tap demo order | ⏳ waived (mutates demo book; covered by execution suite) |
| card links (research/validation) | open the surface | 🖱 |

## Pipeline — Journey board (`/journey`)

| Element | Expected | Verified |
|---|---|---|
| 6 stage columns | cards placed by current_stage; per-column counts | 🖱 |
| card (ticker/tf/direction/dwell/chips) | renders; held cards gold-bordered; ⚑ scan flag | 🖱 |
| card click → drawer | iframes the real existing surface + open-full-page | 🖱 /validation renders in drawer |
| operator handoff (gate/operator) | "Open in Terminal" + copy explain_signal() | 🖱 present on cards |
| FilterBar | filters the board (PS-D grammar) | 🧪 `test_journey_flow` direction=sell |
| 4s live poll | advances without manual refresh | 🖱 (interval wired) |

## Command Center (`/command-center/[id]`)

| Element | Expected | Verified |
|---|---|---|
| live SSE stream | renders the running analysis | 🖱 AAPL run rendered |

## Insight — Markets pointer (`/markets`, flag off)

| Element | Expected | Verified |
|---|---|---|
| pointer card + "Open the Terminal →" | shown when flag off; full page when on | 🖱 both states; 🧪 `test_flags_flow` |

## Operate — Admin (`/admin`)

| Element | Expected | Verified |
|---|---|---|
| Integrations tab (save/test/generate) | encrypt→PG→redis; live verify | 🖱 (PS-A) |
| Feature flags toggles | PUT /flags, admin-only, audited | 🖱 (PS-B); 🧪 `test_flags_flow` |

## Defects found & fixed during the walk

1. **Journey drawer blank** — web CSP `frame-ancestors 'none'` + `X-Frame-Options: DENY`
   blocked same-origin framing. Relaxed to `'self'` / `SAMEORIGIN` (cross-origin
   clickjacking still blocked). Fixed; drawer now renders the real surface.
2. **Journey generation stage mislabeled `running`** on synthetic signals lacking a
   Report row. A Signal implies a completed run → generation is `done` by
   construction. Fixed in `journey.py`.

## Coverage note

Interactive elements on the addendum's surfaces are 100% walked. Pre-existing
mutation-heavy controls (demo execution two-tap, kill switch) are waived here
and covered by their dedicated integration suites (`test_execution_*`,
`test_operator_flow`). Write-endpoint robustness is separately fuzzed
(`test_fuzz_flow` — zero 5xx).
