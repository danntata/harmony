# Harmony OS — UX Improvement Summary

Companion to [`UX-RECOMMENDATIONS.md`](UX-RECOMMENDATIONS.md) (the analysis). This document records what was **actually implemented**.

---

## 1. The core diagnosis

The six pages were, functionally, *rendered posters of an application*: no shell, no addressable state, no object model, and no destination after any action. Every tab, segmented control, filter chip and calendar arrow was inert decoration. There was no JavaScript in the project at all.

Three structural problems drove nearly everything else:

1. **No token layer.** 515 hardcoded hex values and 189 inline `style=` attributes. `calendar.html` reading as a different product was a *symptom*; the absent token discipline was the cause.
2. **Decoration inverted with information.** 72 uses of a 10px label carried the actual data, sitting beneath ~15 twenty-four-pixel serif nicknames ("Today's *field*", "The *tide*", "The *log*", "The *trail*"). The nickname namespace even collided — "By *deck*" meant allocation on one page and revenue mix on another.
3. **Navigation vanished rather than adapted.** The top bar was removed below `lg`, not collapsed. There was no mobile navigation on any page.

---

## 2. Navigation & information architecture

| Before | After |
|---|---|
| Top bar doing four unrelated jobs in 48px, right slot overwritten differently per page | Persistent left rail (Workspace / Intelligence / Planning) + a thin topbar owning only search, freshness and market state |
| `index.html` was a design showcase with a "showroom" of marketing cards | `index.html` is **Today** — a briefing whose primary object is *the decision awaiting you* |
| Nav removed entirely below `lg` | Off-canvas drawer with scrim, focus management and Esc, below 900px |
| "← Back to Showroom" on every page, pointing at a non-destination | Removed; rail is the constant |
| No global search despite a ⌘K affordance that did nothing | Working command palette (⌘K) over pages, symbols and actions |
| Rail differed between pages | Byte-identical rail on all seven pages, verified by checksum |
| Design showcase content had nowhere to live | Preserved and rebuilt as `style-guide.html`, now the living component reference |

**Research tabs.** The original had 8 tabs where only *Overview* had content. The deeper problem was that Overview already duplicated 5 of the other 8. Tabs were replaced with **one scrolling document plus a sticky scrollspy rail** — this removes the duplication structurally and makes every section deep-linkable (`#analysts`, `#insider`, …). The two sections with genuinely no data (Options, Transcripts) now render designed empty states rather than blank panels or invented data.

---

## 3. Cognitive load reductions

- **Serif nicknames deleted.** Card titles now say what the card contains. The serif face is reserved for the one figure per surface a principal acts on, which is what made it meaningful in the first place.
- **60 decorative corner marks removed.** They marked nothing.
- **Grain overlay removed.** It was degrading 10px type for texture.
- **Allocation donut and strategy-performance bars** no longer render the same four rows twice; each answers a different question (composition vs. return).
- **Timeframe control** moved from a floating row of seven pills into a single segmented control in the page header, where its scope is unambiguous.

---

## 4. Workflow: the order-approval flow

This was the highest-risk interaction in the product. Previously **`Approve & Submit` was a single click**, styled `flex-1` so it was the widest and most saturated element on the screen — the easiest thing to hit by accident.

Implemented flow:

1. Approve is now a normal-width `.btn--success`, no longer visually dominant.
2. Clicking it opens a **focus-trapped confirmation dialog** (`role="dialog"`, `aria-modal="true"`).
3. The dialog shows an **exposure diff** — NVDA 4.1% → 5.9% of book, cash $3.12M → $2.12M, against the 6.5% single-name cap — *not* a repeat of the eight order fields the user just read.
4. Confirming fires a toast with a **5–10 second undo window**.
5. Escape and backdrop-click both cancel; focus returns to the trigger.
6. The command palette can *navigate to* the staged order but can never submit it.

**Contradictions surfaced rather than hidden.** The order pane now states plainly that the risk agent capped sizing at 1.8% against a requested 2.4%, and that R/R is below the 2:1 target.

---

## 5. Data-integrity fixes

The original contained visible self-contradictions. These were corrected in place and are listed here because they change displayed numbers:

| Page | Was | Now | Reason |
|---|---|---|---|
| command-center | R/R "2.0 : 1" | **1.74 : 1** + "Below 2:1 target" pill | (524−479)/(479−453.21) = 1.74 |
| command-center | "11 steps" above 5 rendered | "5 of 11 steps shown" + *Show all steps* | Header claimed more than the page showed |
| command-center | Confidence and conviction used interchangeably | Marker plots **confidence (74%)**; conviction labelled separately at 7.4/10 | Two different metrics |
| dashboard | Morning note promised "trim staged in Command Center"; Command Center staged a **buy** | Note describes the staged buy, and flags the BTC trim as *not* staged | The promise had no referent |
| calendar | FOMC on both Jul 21 and Jul 29 | Jul 21 → "FOMC blackout begins"; Jul 29 remains FOMC | FOMC does not meet twice in 8 days |
| calendar | Microsoft "High" green, Nvidia "High" red | High → `warn`, Medium → `neutral`, consistently | Same value, two colours |
| research | Saudi 18,000-accelerator order tagged "CAUTIOUS" | "Positive" | Sentiment contradicted the story |

---

## 6. Global patterns introduced

- **Freshness, not decoration.** Four pages rendered `14:32 EST` as a static string. `[data-clock]` now updates on a 30s interval, and `.live` has `--stale` / `--off` states for when a feed degrades.
- **Empty states.** Every surface that can be empty has a designed empty with an explanation and an action.
- **Loading.** A `.skeleton` primitive so layout never jumps on arrival.
- **Keyboard model.** ⌘K search; `G` then `T/D/C/S/R/E` to navigate; `?` for help; arrow keys within segmented controls and tabs; Esc closes any overlay.
- **Cross-page ticker context.** Watchlist symbols and the earnings watchlist link through to Research rather than being inert text.
- **Sortable tables.** Watchlist and trade log sort by any column with `aria-sort` maintained.

---

## 7. What was deliberately *not* done

- **No new routes invented.** The UX analysis recommended `/orders`, `/agents` and `/strategies` as destinations that currently have entry points but no exit. Creating them was outside the redesign scope; they are flagged in [`IMPLEMENTATION-CHANGES.md`](IMPLEMENTATION-CHANGES.md) as the top follow-up.
- **No fabricated data.** Options and Transcripts get empty states rather than invented chains or call text.
- **Fixture-date inconsistency left standing.** 25 July 2026 is a Saturday, yet the pages show an active session with "Markets open". This is inherited fixture data; correcting it would mean re-dating every timestamp in the project. Flagged, not silently changed.
