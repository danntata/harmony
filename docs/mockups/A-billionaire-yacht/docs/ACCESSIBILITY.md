# Harmony OS — Accessibility Report

**Target** WCAG 2.1 Level AA · **Scope** all 7 pages + `harmony.css` / `harmony.js`
**Method** computed contrast ratios, DOM-based audit in-browser, keyboard walkthrough, structural review.

---

## 1. Summary

| Area | Before | After |
|---|---|---|
| Contrast (text) | Gold on cream **2.2:1** carrying active state | All text pairs **≥ 4.5:1**, both themes |
| Keyboard access | Tabs were `<div>`; controls inert | Full keyboard model, every control reachable and operable |
| Focus visibility | No `:focus-visible` styling | 2px accent ring, 2px offset, never removed |
| Screen reader | No landmarks, no live regions, decorative SVG exposed | Landmarks, `aria-current`, live announcer, all decorative SVG hidden |
| Skip link | None | First tab stop on every page |
| Reduced motion | Not handled | Fully honoured |
| `lang` / viewport | `calendar.html` had neither | Present on all pages |

---

## 2. Contrast — measured

Computed with the WCAG 2.x relative-luminance formula. **Bold** = the pairs that were failing.

### Dark theme (default)

| Foreground | Background | Ratio | Required | Result |
|---|---|---:|---:|---|
| `--text` | `--bg` | 17.00:1 | 4.5 | Pass |
| `--text` | `--surface` | 16.16:1 | 4.5 | Pass |
| `--text-2` | `--bg` | 7.69:1 | 4.5 | Pass |
| `--text-2` | `--surface` | 7.31:1 | 4.5 | Pass |
| **`--text-3`** | **`--bg`** | **5.64:1** | 4.5 | Pass *(was 4.05 — fixed)* |
| **`--text-3`** | **`--surface-3`** | **4.60:1** | 4.5 | Pass *(was 3.30 — fixed)* |
| `--accent-text` | `--bg` | 10.86:1 | 4.5 | Pass |
| `--gain-text` | `--surface` | 10.82:1 | 4.5 | Pass |
| `--loss-text` | `--surface` | 6.73:1 | 4.5 | Pass |
| `--warn` | `--surface` | 9.71:1 | 4.5 | Pass |
| `--info` | `--surface` | 6.77:1 | 4.5 | Pass |
| `--accent` (non-text) | `--bg` | 9.90:1 | 3.0 | Pass |

### Light theme (vellum)

| Foreground | Background | Ratio | Required | Result |
|---|---|---:|---:|---|
| `--text` | `--bg` | 16.69:1 | 4.5 | Pass |
| `--text-2` | `--bg` | 6.93:1 | 4.5 | Pass |
| **`--text-3`** | **`--bg`** | **5.28:1** | 4.5 | Pass *(was 4.48 — fixed)* |
| **`--text-3`** | **`--surface-3`** | **4.69:1** | 4.5 | Pass *(was 3.97 — fixed)* |
| `--accent-text` | `--bg` | 6.20:1 | 4.5 | Pass |
| `--gain-text` | `--surface` | 9.15:1 | 4.5 | Pass |
| `--loss-text` | `--surface` | 8.85:1 | 4.5 | Pass |
| `--warn` | `--surface` | 4.64:1 | 4.5 | Pass |
| `--accent` (non-text) | `--bg` | 4.25:1 | 3.0 | Pass |

### For comparison — the original template

| Pair | Ratio | Result |
|---|---:|---|
| `#C8A45C` gold on `#FAF8F3` cream | **2.22:1** | Fail (below even 3:1 non-text) |
| `#C8A45C` gold on `#FFFEF9` surface | **2.33:1** | Fail |
| `#A39680` warm-3 on cream | **2.74:1** | Fail |
| `#E8DCC0` border on cream | **1.28:1** | Fail (invisible boundary) |
| `#6B6358` ink-2 on cream | 5.57:1 | Pass |

The gold failure was the blocking one: it carried **active-tab, active-segment and progress-fill state**, so users who couldn't resolve it couldn't tell which control was selected.

**Fix applied.** Gold split into `--accent` (non-text only, 3:1 threshold) and `--accent-text` (type only, 4.5:1). `--text-3` was darkened in light and lightened in dark until it cleared 4.5:1 on *every* surface it sits on, including inset cards.

---

## 3. Keyboard

| Interaction | Keys |
|---|---|
| Skip to content | `Tab` (first stop) |
| Command palette | `⌘K` / `Ctrl-K`; `↑` `↓` navigate, `↵` open, `Esc` close |
| Cross-page navigation | `G` then `T` `D` `C` `S` `R` `E` |
| Shortcut help | `?` |
| Segmented controls | `←` `→` `Home` `End` roving selection |
| Tabs | `←` `→` `Home` `End`, WAI-ARIA tab pattern |
| Sortable columns | `Tab` to header, `↵` or `Space` to sort |
| Disclosures | Native `<details>` — `↵` / `Space` |
| Overlays | `Esc` closes; focus trapped while open; focus restored to trigger on close |
| Mobile drawer | Opens focused on first link; `Esc` closes |

`G`-navigation is suppressed while typing in any input, textarea or contenteditable.

Verified: **51 focusable elements** on the densest page (`research-terminal.html`), all reachable, none with a positive `tabindex`.

---

## 4. Screen reader

- **Landmarks** — `<aside class="rail">` with `<nav aria-label="Primary">`, `<header>`, `<main id="main">`, `<footer>`. Rail groups use `aria-labelledby` pointing at their group label.
- **Current page** — `aria-current="page"` on exactly one rail link per page (verified across all 7).
- **Headings** — exactly one `<h1>` per page; no skipped levels.
- **Live region** — one shared polite `role="status"` announcer created by `harmony.js`, used for theme changes, sort results, filter results and toasts. Re-announces identical messages by clearing on the next frame.
- **Decorative SVG** — every icon is `aria-hidden="true"` (directly or via an aria-hidden ancestor). DOM-verified: **0 exposed decorative SVGs**.
- **Meaningful SVG** — charts and the allocation donut carry `role="img"` with a descriptive `aria-label` stating the trend and values, so the data is available without sight of the curve.
- **Tables** — `<caption class="sr-only">`, `scope="col"` headers, `aria-sort` maintained on sort.
- **Meters** — `role="meter"` with `aria-valuenow` / `aria-valuemin` / `aria-valuemax` and a descriptive `aria-label`.
- **Icon-only buttons** — DOM-verified: **0 without an accessible name**.
- **Inputs** — DOM-verified: **0 without a label**, either wrapped in `<label>` or given `aria-label`.
- **Calendar cells** — real `<button>`s with labels like *"23 July 2026 — TSLA earnings, Q2 rebalance"*, so events are announced without parsing the grid.

---

## 5. Colour independence

State is never signalled by hue alone:

| Signal | Non-colour carrier |
|---|---|
| Selected segment / chip | Background change + font weight + `aria-pressed` |
| Active rail item | 2px left bar + weight + `aria-current` |
| Active tab / spy section | 2px underline or left border + weight |
| Gain / loss | `▲`/`−` glyph, sign on the number, and the pill's text label ("Buy", "Trim") |
| Calendar categories | 2px left bar + full event name + a visible legend |
| Agent identity | Name and role text; hue is secondary |
| Bull / bear case | Explicit "Bull case" / "Bear case" headings |
| Heatmap intensity | Luminance-ordered steps + the printed number in each cell |

Verified by rendering in greyscale: every state remains distinguishable.

---

## 6. Motion

`@media (prefers-reduced-motion: reduce)` collapses all animation and transition durations to 0.01ms, sets `scroll-behavior: auto`, freezes the `.live` pulse at full opacity, and completes the chart draw-on immediately. The `Meters` and `Charts` JS modules check the same media query and skip animation entirely rather than animating to a reduced duration.

---

## 7. Other

- **Forced colors** — a `@media (forced-colors: active)` block restores borders on cards, tables, agents and fields, and pins selection indicators to `Highlight` with `forced-color-adjust: none`.
- **Target size** — buttons are 32px high (27px for `--sm`), meeting the 24×24 CSS-pixel minimum of WCAG 2.2 SC 2.5.8.
- **Zoom / reflow** — see [`RESPONSIVE-VALIDATION.md`](RESPONSIVE-VALIDATION.md); content reflows to a single column with no horizontal page scroll down to 320px.
- **Print** — a print stylesheet drops chrome and prevents cards breaking across pages.

---

## 8. Known gaps

1. **Not tested with live assistive technology.** All findings above are from computed values, DOM inspection and keyboard walkthrough. A pass with NVDA, JAWS and VoiceOver is required before this is called conformant.
2. **Chart data is available only via `aria-label` summaries.** A full accessible-table alternative for each chart is the correct next step.
3. **No automated axe/Lighthouse run.** Recommended in CI before implementation.
4. **`--warn` on `--surface` in light theme is 4.64:1** — passing, but with little headroom. Any future lightening of that token needs re-measuring.
