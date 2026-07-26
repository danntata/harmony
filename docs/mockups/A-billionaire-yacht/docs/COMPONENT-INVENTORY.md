# Harmony OS — Component Inventory

**Version** 1.0.0 · All components defined in `assets/harmony.css`, behaviour in `assets/harmony.js`.
Rendered live in [`style-guide.html`](../style-guide.html).

Legend — **JS**: requires `harmony.js`. **A11y**: has explicit accessibility contract.

---

## Layout & shell

| Component | Class / API | JS | Used on | Notes |
|---|---|:--:|---|---|
| App shell | `.app` | | all | 2-col grid, rail + main |
| Left rail | `.rail`, `.rail__brand`, `.rail__nav`, `.rail__group-label`, `.rail__link`, `.rail__badge`, `.rail__foot` | ● | all | Off-canvas drawer < 900px, focus-trapped, `aria-current="page"` |
| Top bar | `.topbar`, `.topbar__trigger`, `.topbar__search`, `.topbar__spacer`, `.topbar__meta` | ● | all | Sticky, backdrop-blur; search collapses to icon < 760px |
| Page frame | `.page`, `.page-head`, `.page-head__title`, `.page-head__sub`, `.page-head__actions` | | all | Max 1480px |
| Footer | `.foot` | | all | |
| Skip link | `.skip-link` | | all | ● First tab stop, targets `#main` |

## Surfaces

| Component | Class / API | Used on | Notes |
|---|---|---|---|
| Card | `.card` + `--raised` `--inset` `--accent` `--flush` `--interactive` | all | `container-type: inline-size` |
| Card parts | `.card__head`, `.card__title`, `.card__body`, `.card__divider` | all | |
| Insight panel | `.insight`, `.insight__mark`, `.insight__body`, `.insight__lede`, `.insight__text`, `.insight__actions` | dashboard, research | AI narrative block |

## Data display

| Component | Class / API | JS | Used on | Notes |
|---|---|:--:|---|---|
| Stat | `.stat`, `.stat__value` (+`--hero` `--lg` `--sm`), `.stat__sup`, `.stat__delta` | | all | `--hero` sizes via `cqi` |
| Stat head | `.stat-head`, `.stat-head__aside` | | dashboard, index, command, research | Wraps instead of colliding |
| Stat grid | `.stat-grid` | | research | Auto-fit |
| Table | `.table-wrap`, `.table`, `.n`, `.c`, `.table__sym`, `.table__sub` | ● | dashboard | Sortable via `data-sortable` + `th[data-sort="num\|str"]`; `aria-sort` maintained |
| Definition list | `.dl`, `.dl__row` | | research | `<dl>`/`<dt>`/`<dd>` |
| Meter | `.meter`, `.meter__fill` (+`--gain` `--loss` `--neutral`) | ● | dashboard, command, research, index | **API: `data-fill="0.62"` (0–1)**, animates `scaleX`, never `width` |
| Meter row | `.meter-row`, `.meter-row__head` | | dashboard, research | Label + value + bar |
| Consensus scale | `.scale`, `.scale__ticks`, `.scale__track`, `.scale__marker` | | command | Diverging loss→gain track |
| Donut | `.donut`, `.donut__center`, `.donut__seg` | | dashboard | SVG `stroke-dasharray`; siblings dim on hover |
| Legend | `.legend`, `.legend__row`, `.legend__key`, `.legend__dot` | | dashboard, calendar | |
| Chart | `.chart`, `.chart__line` (+`--bench` `--gain` `--loss` `--draw`), `.chart__dot`, `.chart__grid`, `.chart__axis`, `.chart__badge`, `.chart__badge-text` | ● | dashboard, vibe, research | `--draw` path length measured at runtime |
| Heatmap | `.heatmap`, `.heatmap__row`, `.heatmap__label`, `.heatmap__cell` (+`--head` `--empty`) | | vibe | Intensity via `data-v="g1…g4 / l1…l4 / flat"`, luminance-ordered |
| Calendar | `.cal`, `.cal__head`, `.cal__dayname`, `.cal__grid`, `.cal__cell` (+`--muted` `--today`), `.cal__date`, `.cal__event` (+ 5 category modifiers) | ● | calendar | Collapses to agenda list < 720px |

## Controls

| Component | Class / API | JS | Used on | Notes |
|---|---|:--:|---|---|
| Button | `.btn` + `--primary` `--secondary` `--ghost` `--success` `--danger` `--icon`, sizes `--sm` `--lg` `--block` | | all | 32px default target |
| Pill / badge | `.pill` + `--gain` `--loss` `--accent` `--warn` `--info` `--neutral` `--outline` | | all | Always carries a text label |
| Segmented control | `.segmented`, `.segmented__btn` | ● | dashboard, command, vibe, research, calendar | `data-segmented="Name"`, `aria-pressed`, arrow-key roving |
| Chip | `.chip` | ● | vibe (templates), calendar (filters) | `aria-pressed`; filters via `data-chipset="#target"` + `data-cat` |
| Field | `.field`, `.field__input` | | dashboard, research, style-guide | `:focus-within` ring |
| Composer | `.composer`, `.composer__input`, `.composer__foot` | | vibe | Large NL input |
| Keycap | `.kbd` | | all | |
| Tabs | `[role="tablist"]`, `.tabs`, `.tabs__tab` | ● | *(available; research uses scrollspy instead)* | Full WAI-ARIA tab pattern |
| Scrollspy | `.spy`, `.spy__link` + `data-spy` | ● | research | `IntersectionObserver`, sets `aria-current` |

## Agent & conversation

| Component | Class / API | Used on | Notes |
|---|---|---|---|
| Agent card | `.agent`, `.agent__head`, `.agent__avatar`, `.agent__name`, `.agent__role`, `.agent__score`, `.agent__quote` + `--momentum` `--risk` `--macro` `--flow` `--sentiment` | command, style-guide | Hue via `--agent-hue`, always paired with a name |
| Reasoning chain | `.chain`, `.chain__step`, `.chain__dot` (+`--active` `--done`), `.chain__meta`, `.chain__body`, `.chain__foot` | command | Connector line auto-hides on last step |
| Message thread | `.thread`, `.msg` (+`--user` `--agent`), `.msg__avatar`, `.msg__bubble`, `.msg__meta`, `.msg__text` | vibe | |
| Thinking dots | `.thinking` (3 `<span>`) | command, vibe | Respects reduced-motion |
| Live indicator | `.live` (+`--stale` `--off`) | all | Freshness, not decoration |
| News item | `.news`, `.news__item`, `.news__meta`, `.news__source`, `.news__title`, `.news__body` | research | |
| Disclosure | `.disclosure`, `.disclosure__chev`, `.disclosure__panel` | command, vibe, index | Native `<details>` |

## Overlays & feedback

| Component | Class / API | JS | Used on | Notes |
|---|---|:--:|---|---|
| Command palette | `.palette-backdrop`, `.palette`, `.palette__search`, `.palette__input`, `.palette__results`, `.palette__group`, `.palette__item`, `.palette__empty`, `.palette__foot` | ● | all | ⌘K/Ctrl-K, ranked search, `role="dialog"`, focus restore. **Never executes destructive actions** — routes to confirmation |
| Confirmation sheet | `.sheet-backdrop`, `.sheet`, `.sheet__head`, `.sheet__title`, `.sheet__body`, `.sheet__foot` | ● | command | `data-confirm-open` / `-cancel` / `-accept`; focus-trapped |
| Exposure diff | `.diff`, `.diff__row`, `.diff__label`, `.diff__arrow` | | command | Shows *position change*, not order fields |
| Toast | `.toasts`, `.toast` (+`--gain` `--loss` `--accent`), `.toast__undo` | ● | command | Optional undo window |
| Empty state | `.empty`, `.empty__art`, `.empty__title`, `.empty__body` | | research | Options + Transcripts |
| Skeleton | `.skeleton` | | style-guide | Shimmer, reduced-motion safe |

## Utilities

Grid `.grid .g-2 .g-3 .g-4 .g-12 .g-auto .g-auto-sm .g-auto-lg` · `.col-3`…`.col-12`
Flex `.row` `--between` `--end` `--top` `--baseline` `--wrap` · `.col` · `.spacer` · `.gap-1`…`.gap-6`
Type `.t-2xs`…`.t-3xl` · `.w-500/600/700` · `.label` · `.num` · `.figure` · `.mono` · `.tr` `.tc` · `.truncate` `.nowrap`
Value `.gain` `.loss` `.muted` `.dim`
Other `.mt-1`…`.mt-6` `.mb-2`…`.mb-4` · `.divider` · `.scroll-x` `.scroll-y` · `.max-h-72` · `.hide` · `.sr-only`

---

## JavaScript modules

All are opt-in via data-attributes and no-op when their markup is absent, so one bundle ships everywhere.

| Module | Trigger | Responsibility |
|---|---|---|
| `Theme` | `[data-theme-toggle]` | Dark/light, persisted, OS-aware |
| `Live` | — | Single shared `aria-live` announcer |
| `Rail` | `[data-rail-trigger]` | Drawer, scrim, focus, Esc |
| `Palette` | `[data-palette-open]`, ⌘K | Ranked search over pages/symbols/actions |
| `Segmented` | `[data-segmented]` | Roving selection, arrow keys, emits `segment:change` |
| `Tabs` | `[role="tablist"]` | WAI-ARIA tab pattern |
| `Spy` | `[data-spy]` | Scrollspy via `IntersectionObserver` |
| `Chips` | `[data-chipset]` | Multi-select filtering with "All" reset |
| `Sort` | `table[data-sortable]` | Column sort, numeric-aware, `aria-sort` |
| `Meters` | `.meter__fill[data-fill]` | Animate in on scroll, instant under reduced-motion |
| `Charts` | `.chart__line--draw` | Measures path length for exact draw-on |
| `Toast` | `Harmony.Toast.show()` | Notifications with undo |
| `Confirm` | `[data-confirm-*]` | Order approval, focus trap, undo toast |
| `Clock` | `[data-clock]` | Turns a static timestamp into live freshness |
| `Shortcuts` | `G` + key, `?` | Cross-page navigation |

Public surface: `window.Harmony = { Theme, Toast, Palette, Live }`.
