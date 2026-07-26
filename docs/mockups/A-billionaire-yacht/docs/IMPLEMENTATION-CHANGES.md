# Harmony OS — Implementation Changes

Complete list of what changed, why, and what an implementation team needs to know.

---

## 1. File map

### Added

| File | Bytes | Purpose |
|---|---:|---|
| `assets/harmony.css` | 60,369 | The design system. Single source of truth for all visual output. |
| `assets/harmony.js` | 28,336 | App shell behaviour. 15 modules, no dependencies, no build step. |
| `style-guide.html` | 27,159 | Living component reference. Preserves the original showcase content, rebuilt against the new system. |
| `docs/DESIGN-SYSTEM.md` | — | Token and principle documentation. |
| `docs/COMPONENT-INVENTORY.md` | — | Every component, its API, and where it is used. |
| `docs/UX-RECOMMENDATIONS.md` | — | UX analysis (produced first, drove the rebuild). |
| `docs/UX-IMPROVEMENTS.md` | — | What was actually implemented. |
| `docs/ACCESSIBILITY.md` | — | Measured contrast, keyboard model, SR contract, known gaps. |
| `docs/RESPONSIVE-VALIDATION.md` | — | Breakpoint behaviour and measured results. |
| `docs/IMPLEMENTATION-CHANGES.md` | — | This file. |

### Rewritten

All six original pages, rebuilt on the shared shell:
`index.html` · `dashboard.html` · `command-center.html` · `vibe-trading.html` · `research-terminal.html` · `calendar.html`

### Removed (from every page)

- `<script src="https://cdn.tailwindcss.com">` — a CDN build never intended for production
- Six near-duplicate inline `<style>` blocks (~45 lines each, with drift between them)
- 515 hardcoded hex values
- The `.grain` texture overlay
- 60 decorative `.corner` marks
- "← Back to Showroom" links

---

## 2. Architecture

**Before:** six standalone documents, each carrying its own copy of the styles, no shared assets, no scripts.

**After:**

```
harmony.css   ← every visual decision
harmony.js    ← every behaviour
    ↑
    └── 7 pages, identical shell, page-specific content only
```

Verified: `0` Tailwind references, `0` page-level `<style>` blocks, `0` raw hex colours (one commented exception for NVIDIA brand green), identical rail markup across all 7 pages (checksum-matched).

Total HTML grew from 198KB to 222KB. That is *not* bloat from duplication — it is the accessibility scaffolding (labels, ARIA, captions, real `<button>`s, empty states) that replaced 515 inline colours and six copied stylesheets. The styling that was duplicated six times is now in one 60KB file that caches once.

---

## 3. Breaking changes for implementers

These change component contracts. Anything consuming the old markup must be updated.

| Component | Old API | New API |
|---|---|---|
| **Meter / progress** | `<div style="width:62%">` | `<div class="meter__fill" data-fill="0.62">` — value is **0–1**, animates `scaleX`. Never set `width`. |
| **Heatmap cell** | `style="background:rgba(31,110,61,0.28)"` | `data-v="g1…g4 / l1…l4 / flat"` |
| **Active state** | `.active` class | `aria-pressed="true"` (segmented, chips) or `aria-selected="true"` (tabs) or `aria-current="page"` (nav) |
| **Tabs** | `<div class="tab active">` | `<button role="tab" aria-selected aria-controls>` inside `[role="tablist"]` |
| **Colour** | Hex literal | `var(--token)` |
| **Research tabs** | 8 tab panels | One scrolling document + `[data-spy]` scrollspy rail |

---

## 4. Page-by-page

### `index.html` — showcase → **Today**
Was a design showcase (palette swatches, type specimens, five principles, a marketing "showroom" grid). Now a briefing page whose primary object is *the decision awaiting you*: staged order, book snapshot, next catalysts, recent agent activity, and utility entry points. Showcase content preserved in `style-guide.html`.

### `dashboard.html` — reference implementation
Content preserved in full. Hero NLV restructured into a wrapping `.stat-head` (it previously overflowed its column). Watchlist and trade log became sortable tables with captions and scoped headers. Serif nicknames removed. Morning note corrected to match what is actually staged.

### `command-center.html`
Previously used `.seg-btn` and `.gold-text` **without defining them** — those controls rendered unstyled in the original. Now: consensus scale, reasoning chain, five agent cards, and a staged order with a real approval flow (confirmation dialog → exposure diff → undo toast). Three data contradictions corrected (see §5).

### `vibe-trading.html` — → **Strategy Studio**
Composer, template chips, conversation thread and tear-sheet rebuilt. The 9-year monthly heatmap now uses semantic intensity steps instead of 108 inline `rgba()` values.

### `research-terminal.html`
8 tabs (7 of them dead, and Overview duplicating 5 of the other 8) replaced by one scrolling document with a sticky scrollspy rail and 8 deep-linkable sections. Options and Transcripts get designed empty states rather than blank panels or invented data.

### `calendar.html` — the largest single repair
Was a different design language entirely: different tokens (`.card-soft`, `.glass-cream`, `.text-warm-2`), different brand name (**"Harmony Capital"**), different avatar (`DY`), different nav label (`AI Centre`), raw Tailwind palette colours (`rose-700`, `emerald-700`, `zinc-700`, `stone-100`), **no `<meta name="viewport">`** and **no `lang` attribute**. Now fully unified, with working category filters, a legend, and a mobile agenda view.

---

## 5. Displayed numbers that changed

Corrected because the original contradicted itself. Review these against the real data source before shipping:

1. **R/R `2.0 : 1` → `1.74 : 1`** (command-center) — the order's own fields imply 1.74; added a "Below 2:1 target" warning.
2. **"11 steps" → "5 of 11 steps shown"** (command-center) — the header claimed more than the page rendered.
3. **Confidence vs conviction disambiguated** (command-center) — the consensus marker now explicitly plots confidence (74%), with conviction labelled separately at 7.4/10.
4. **Morning note rewritten** (dashboard) — it promised a trim "staged in the Command Center", which stages a *buy*. Now describes the staged buy and flags the BTC trim as not staged.
5. **FOMC Jul 21 → "FOMC blackout begins"** (calendar) — FOMC cannot meet twice in 8 days; Jul 29 retained.
6. **Earnings impact colours normalised** (calendar) — "High" was green for Microsoft and red for Nvidia. Now High → warn, Medium → neutral.
7. **WSJ Saudi order sentiment `CAUTIOUS` → `Positive`** (research) — an 18,000-accelerator order contradicted the negative tag.

---

## 6. Follow-up work, prioritised

**P0 — required before production**
1. **Three destinations still have entry points but no exit.** `Approve & submit` should land on an order-status view; the dashboard's agent activity should link to an agent index; "Recently built" should link to a strategies list. Currently they resolve to the nearest existing page.
2. **Self-host the fonts.** Google Fonts is still a third-party request and a privacy consideration.
3. **Assistive-technology testing.** Everything in the accessibility report is computed or DOM-verified; nothing has been driven by NVDA, JAWS or VoiceOver.
4. **Replace fixture data with a real feed.** All figures are static. Note that 25 July 2026 is a Saturday yet the pages show an open session — inherited from the original fixtures and deliberately not silently re-dated.

**P1**
5. Derive numbers from one source. Several of the contradictions in §5 exist because the same value was typed in multiple places.
6. Accessible table alternatives for charts.
7. Automated axe/Lighthouse in CI.
8. Real device testing (iOS Safari `backdrop-filter`, `100dvh`).

**P2**
9. Collapse the rail to icon-only at intermediate widths (`--rail-w-collapsed` is already defined and unused).
10. Persist command-palette recents.
11. Extract the shell into a template/partial — it is currently duplicated across 7 files, which is correct for a static prototype but should be componentised on adoption.

---

## 7. Verification performed

| Check | Result |
|---|---|
| HTML well-formedness, all 7 pages | Pass, 0 unbalanced tags |
| Tailwind references | 0 |
| Page-level `<style>` blocks | 0 |
| Raw hex colours | 0 (1 commented brand exception) |
| Legacy Tailwind palette classes | 0 |
| `Harmony Capital` occurrences | 0 |
| `meter__fill` using `style="width"` | 0 |
| `aria-current="page"` per page | Exactly 1, correct target, all 7 |
| Rail markup identical across pages | Checksum-matched, all 7 |
| Scrollspy links → real section ids | 8/8 resolve |
| Exposed decorative SVGs (DOM) | 0 |
| Unlabelled inputs (DOM) | 0 |
| Icon-only buttons without a name (DOM) | 0 |
| Contrast, all text pairs, both themes | ≥ 4.5:1 |
| Horizontal page overflow, 320→1920px | None at any width |
| Order approval flow | Dialog opens, focus traps, diff renders, undo fires |

**Not verified:** live assistive technology, physical devices, cross-browser beyond the test browser, automated axe/Lighthouse.
