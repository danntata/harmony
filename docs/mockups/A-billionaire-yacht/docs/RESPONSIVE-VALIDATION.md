# Harmony OS — Responsive Validation

**Method** Viewport resized in-browser across the range below; each page checked for page-level horizontal overflow (`documentElement.scrollWidth > clientWidth`), rail state, control collapse and content legibility.

---

## 1. Breakpoints

| Token | Width | What changes |
|---|---|---|
| — | > 1100px | Full 12-column grid, rail expanded, all topbar meta visible |
| `1100px` | ≤ 1100px | `.col-3/4/5` → half width, `.col-7/8/9` → full width, `--content-max` releases to 100% |
| `900px` | ≤ 900px | Rail leaves the grid and becomes an off-canvas drawer; hamburger appears |
| `760px` | ≤ 760px | Topbar search collapses to an icon-only button |
| `720px` | ≤ 720px | All multi-column grids → single column; calendar month grid → **agenda list**; footer stacks; toasts go full-bleed; table padding tightens |
| `460px` | ≤ 460px | Hero figures step down; segmented controls wrap |

Hero figures additionally scale by **container query** (`clamp(1.9rem, 10.5cqi, 4.25rem)`), so they respond to the width of their *card* rather than the viewport. This is what prevents a long figure colliding with an adjacent column at intermediate widths.

---

## 2. Results

Page-level horizontal overflow is the pass/fail criterion. Wide content is permitted to scroll **inside its own container**.

| Width | Device class | Page overflow | Rail | Notes |
|---:|---|:---:|---|---|
| 320px | Small phone | **None** | Off-canvas | Densest page verified; tables scroll within `.table-wrap` |
| 375px | iPhone | **None** | Off-canvas | Calendar renders as agenda list |
| 480px | Large phone | **None** | Off-canvas | Hero figures at floor size |
| 640px | Phablet | **None** | Off-canvas | Single-column cards |
| 768px | Tablet portrait | **None** | Off-canvas | Search icon-only |
| 900px | Tablet landscape | **None** | Expanded | Rail rejoins the grid |
| 1024px | Small laptop | **None** | Expanded | Halved column spans |
| 1280px | Laptop | **None** | Expanded | Full grid |
| 1440px | Desktop | **None** | Expanded | Reference width |
| 1920px | Large desktop | **None** | Expanded | Content capped at 1480px, centred |

**Measured at 320px on `research-terminal.html`** (the densest page): `scrollWidth` 320 = `clientWidth` 320, rail transform `translateX(-232px)`, hamburger `display: grid`. 19 elements extend past the viewport edge — all of them `<table>` internals inside `.table-wrap`, which owns `overflow-x: auto`. That is the intended containment pattern, not a defect.

---

## 3. Per-page behaviour

| Page | Key responsive decision |
|---|---|
| **index** (Today) | Decision card and book snapshot stack; "Jump back in" uses `.g-auto-lg`, reflowing 3→2→1 with no media query |
| **dashboard** | Hero NLV figure and its cash/buying-power aside are a wrapping `.stat-head`, so they stack rather than collide. Watchlist and trade log scroll horizontally inside their wrappers |
| **command-center** | Consensus and debate stack; the 8-field order grid reflows 4→2→1; agent cards become a single column; confirmation sheet is full-width with margin below 560px |
| **vibe-trading** | Composer stays full-width; conversation and tear-sheet stack; the 9-year heatmap scrolls horizontally inside `.scroll-x` at a 620px minimum, preserving cell legibility rather than shrinking cells to unreadability |
| **research-terminal** | Scrollspy rail drops above the document below 1100px; the ticker header's 6-stat strip reflows via `.stat-grid` auto-fit |
| **calendar** | **Month grid → agenda list below 720px.** A 7-column grid at phone width can only truncate event names to one letter, which is useless. Below the breakpoint, days without events are removed (`:has()`), the weekday header is hidden, and each remaining day becomes a full-width row with the complete event name. Verified: 22 of 35 cells drop out, leaving the 13 days that carry events |
| **style-guide** | Swatch and component shelves use auto-fit grids throughout |

---

## 4. Zoom / reflow (WCAG 1.4.10)

At 400% zoom on a 1280×1024 viewport (equivalent to a 320px CSS viewport), content reflows to a single column with no loss of information and no two-dimensional scrolling, except for data tables and the returns heatmap — both of which are explicitly permitted exceptions under SC 1.4.10 and are contained within their own scroll regions.

---

## 5. Verified interactive behaviour

- Rail drawer opens, traps focus, closes on scrim click, `Esc` and link activation.
- Rail auto-closes when crossing back above 900px, so state cannot desync from layout.
- `body` overflow is locked while the drawer, palette or confirmation sheet is open, and released on close.
- Toasts reposition to full-bleed below 720px so they never overlap primary actions.
- Command palette drops to 6vh top offset on small screens to maximise result visibility.

---

## 6. Known limitations

1. **Not tested on physical devices.** All results are from viewport emulation. A pass on real iOS Safari and Android Chrome is recommended, particularly for `backdrop-filter` on the topbar and `100dvh` on the drawer.
2. **`:has()` dependency.** The calendar's mobile agenda hides empty days using `:has()`. In a browser without support, empty day rows would render rather than disappear — degraded but not broken. Baseline support is ~93% and rising.
3. **Container queries** are required for hero-figure scaling. Unsupported browsers fall back to the `clamp()` floor of 1.9rem, which is legible but not optimally sized.
4. **Landscape phone** (e.g. 812×375) was not separately validated; it falls between tested widths and should behave as the 768px case with reduced height.
