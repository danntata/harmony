# Harmony OS — Design System

**Version** 1.0.0 · **Source of truth** `assets/harmony.css` · **Behaviour** `assets/harmony.js`
**Live reference** [`style-guide.html`](../style-guide.html) — every component rendered with the shipping classes.

---

## 1. Direction

The template arrived as "Direction A · Billionaire Yacht": cream, gold, Cormorant Garamond, an old-money editorial register. The brief asked for the density and precision of Bloomberg Terminal, Linear and Stripe Dashboard.

Rather than discard the brand equity, the system **keeps the identity and rebuilds the mechanics**:

| Kept | Replaced |
|---|---|
| Gold as the single accent | Gold as a *text* colour at 2.2:1 |
| Cormorant for ceremonial figures | Cormorant for section headings and nicknames |
| Warm "vellum" surface treatment | Cream as the only option |
| Restraint as a principle | Decoration that carried no information |

The workspace now defaults to a **dark theme** (the trading-desk expectation), with the cream **vellum theme** preserved as a first-class mode. Both are driven from the same token set, so the direction is reversible from variables alone.

> **Standing assumption:** dark-default was a judgement call, not a stated requirement. If the principal wants vellum as the default, change one line — the fallback in each page's pre-paint script — and nothing else moves.

---

## 2. Principles

1. **Money is shown, not shouted.** Figures a principal acts on get the serif face and tabular figures. Colour carries direction, never volume.
2. **Density without noise.** A 13px base on a 4px grid. Decoration earns its place or it is removed.
3. **One accent, used precisely.** Gold marks the current thing and the primary action. Green and red mean gain and loss and nothing else.
4. **State is never colour alone.** Selected, active and categorical states carry a shape, weight or label as well as a hue.
5. **The irreversible asks twice.** Anything moving real money shows an exposure diff, requires explicit confirmation, and leaves an undo window.

---

## 3. Tokens

All tokens live in `:root` and are overridden per theme by `[data-theme='light']`. **No component hardcodes a colour.**

### 3.1 Colour — semantic, not literal

| Token | Role | Dark | Light |
|---|---|---|---|
| `--bg` | Page canvas | `#0A0C0F` | `#FAF8F3` |
| `--bg-inset` | Recessed wells | `#070809` | `#F1ECE1` |
| `--surface` | Card default | `#101318` | `#FFFEF9` |
| `--surface-2` | Raised card, controls | `#161A20` | `#F7F3EA` |
| `--surface-3` | Active / pressed | `#1D222A` | `#F1EADC` |
| `--border` | Default hairline | `#232830` | `#E3D8C0` |
| `--border-strong` | Emphasised edge | `#333A45` | `#CFC0A0` |
| `--text` | Primary copy | `#EDEFF2` | `#1A1815` |
| `--text-2` | Secondary copy | `#9BA3AF` | `#5C554A` |
| `--text-3` | Labels, meta | `#828A99` | `#6E6758` |
| `--accent` | Gold, non-text use | `#D9B36C` | `#8B7437` |
| `--accent-text` | Gold, text-safe | `#E0BC7A` | `#6E5B28` |
| `--gain` / `--gain-text` | Positive | `#3DD68C` / `#4ADE9B` | `#17683A` / `#12522E` |
| `--loss` / `--loss-text` | Negative | `#F2555A` / `#FF6B70` | `#A32B2B` / `#8B2222` |
| `--warn` | Attention | `#E8B341` | `#9A6B10` |
| `--info` | Neutral category | `#5B9DF9` | `#1F5FA8` |

**Why two golds.** The heritage `#C8A45C` measures **2.2:1** on cream — below even the 3:1 non-text threshold — yet the original used it for active tabs, active segments and progress fills. `--accent` now covers non-text use (fills, bars, indicators) where 3:1 applies; `--accent-text` is the only gold permitted on type, and clears 4.5:1 in both themes.

Every `*-subtle` variant is a `color-mix`/rgba of its base, used for pill and badge grounds.

### 3.2 Spacing — 4px base

`--sp-1` 4 · `--sp-2` 8 · `--sp-3` 12 · `--sp-4` 16 · `--sp-5` 20 · `--sp-6` 24 · `--sp-8` 32 · `--sp-10` 40 · `--sp-12` 48 · `--sp-16` 64 · `--sp-20` 80

### 3.3 Radius

`--r-xs` 3 · `--r-sm` 5 · `--r-md` 8 · `--r-lg` 12 · `--r-xl` 16 · `--r-2xl` 22 · `--r-full`

Cards are `--r-lg`. Controls are `--r-md`. Pills and chips are `--r-sm`/`--r-full`. The original mixed 14px, 16px, `rounded-xl`, `rounded-2xl` and `rounded-3xl` across pages; that is now one scale.

### 3.4 Typography

Three faces, each with exactly one job:

| Face | Token | Job |
|---|---|---|
| **Inter** | `--font-sans` | Labels, body, navigation, tables. Chosen for legibility at 10–14px and its tabular figures. |
| **Cormorant Garamond** | `--font-serif` | The *one* figure per surface a principal acts on (`.figure`, `.stat__value--hero`). Kept scarce so it still carries weight. |
| **JetBrains Mono** | `--font-mono` | Every table figure, timestamp, delta and identifier. Tabular by default so digits never reflow as prices tick. |

Scale: `--fs-2xs` 10 · `--fs-xs` 11 · `--fs-sm` 12 · `--fs-base` 13 · `--fs-md` 14 · `--fs-lg` 16 · `--fs-xl` 20 · `--fs-2xl` 24 · `--fs-3xl` 32 · `--fs-4xl` 40 · `--fs-5xl` 52 · `--fs-6xl` 68.

10px is permitted **only** for `.label` (uppercase, tracked, 600 weight). It is never body copy.

### 3.5 Elevation

Four shadow steps (`--shadow-sm` → `--shadow-xl`) plus `--inner-hi`, a 1px inner highlight that survives from the original's "pressed, not projected" instinct. In dark theme shadows are true black at low alpha; in light they are warm beige, preserving the vellum feel.

### 3.6 Motion

`--dur-instant` 80ms · `--dur-fast` 140ms · `--dur-base` 220ms · `--dur-slow` 380ms
`--ease-out` `cubic-bezier(.16,1,.3,1)` · `--ease-in-out` `cubic-bezier(.65,0,.35,1)`

Only compositor-friendly properties are animated: `transform` and `opacity`. **`width` is never animated** — the meter component was rewritten to use `scaleX` for this reason.

`prefers-reduced-motion: reduce` collapses all durations to 0.01ms, freezes the live pulse and completes the chart draw-on instantly.

---

## 4. Layout

```
.app  (grid: rail | main)
├── .rail        sticky, full height, off-canvas < 900px
└── .main
    ├── .topbar  sticky, backdrop-blur
    ├── .page    max-width 1480px, flex column, gap --sp-4
    └── .foot
```

A 12-column grid (`.grid.g-12` + `.col-*`) handles page composition, collapsing to halves at 1100px and to a single column at 720px. Auto-fit grids (`.g-auto`, `.g-auto-sm`, `.g-auto-lg`) handle card shelves without media queries.

`.card` declares `container-type: inline-size`, so hero figures size to their **card** via `cqi` rather than the viewport. This is what stops a wide number overflowing a narrow column — the single most common layout failure in a dense finance UI.

---

## 5. Theming

Theme is resolved **before first paint** by a small inline script in each `<head>`, which reads `localStorage['harmony.theme']` and falls back to `prefers-color-scheme`. This avoids a flash of the wrong surface. `harmony.js` then re-syncs the toggle controls.

To change the default, edit the fallback in that script. To add a third theme, add a `[data-theme='name']` block defining the same token names — no component changes required.

---

## 6. Rules for contributors

- **Never** write a raw colour in a page. Every colour is `var(--token)`. The only sanctioned exception in the codebase is the NVIDIA brand green in `research-terminal.html`, which is commented as such.
- **Never** animate `width`, `height`, `top` or `left`. Use `transform`.
- **Never** signal state with hue alone. Add a weight, shape, icon or text label.
- Inline `style=` is for one-off geometry only (chart heights, `--fill`, `--agent-hue`).
- New component → add it to `harmony.css` and render it in `style-guide.html`. If it isn't in the style guide it isn't in the system.
