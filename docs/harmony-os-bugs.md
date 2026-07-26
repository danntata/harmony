# Harmony OS rebuild — bug log

Issues found while porting the front end. Fixed items stay listed so the
regression is visible if it ever returns.

## Fixed

| # | Where | Bug | Fix |
|---|---|---|---|
| 1 | `next.config.ts` | React never hydrated in dev. Production CSP lacks `'unsafe-eval'`; the Next dev bundler evaluates its HMR runtime with `eval()`, so the bundle silently failed to execute — server HTML, no interactivity, **no console error**. | `'unsafe-eval'` added in development only. Shipped policy unchanged. |
| 2 | `CommandPalette.tsx` | Duplicate React keys — a group label recurs non-consecutively via aliases. React's duplicate-key recovery kept stale rows, pushing the symbol action below the page list and breaking "gold h4 launches in one action". | Key on the group's first row index. |
| 3 | `CommandPalette.tsx` | Any word parsed as a ticker → "Launch analysis · CALENDAR". One keystroke from spending an LLM run on a non-existent symbol. | Launch offered only for a known alias, an explicit timeframe, or a ticker-shaped token that is not a page name. |
| 4 | `lib/format.ts` | `Intl.DateTimeFormat` threw `RangeError: Invalid time value` on unparseable vendor dates, crashing the whole surface. | All date helpers resolve to a real `Date` or return an em dash. |
| 5 | `harmony_core/market.py` | Earnings calendar served `{"ticker":"I","name":"n","report_date":"f"}` — an Alpha Vantage rate-limit body iterated character-by-character and cached. It ranked **first** because `report_date >= today` is a *string* compare, so non-date text sorts above real dates. | Rows validated (real ticker + ISO date) on write **and** read; poisoned cache cleared. |
| 6 | `app/page.tsx` | `★` rendered as a box inside `.pill` — that class uses the mono face and JetBrains Mono has no such glyph. | Rating shown as a numeral in pills. |
| 7 | `app/dashboard/page.tsx` | `.table__sub` is an **inline** secondary label in this system; the missing JSX space produced `NVDAUnassigned` / `+$1,730+96.10%`. | Explicit `{" "}` separators. |
| 8 | verification method | Contrast checker ignored alpha, so translucent pill grounds (`rgba` at 13%) measured as opaque and produced false failures. | Checker composites every ancestor background down to the page ground. |
| 9 | `command-center/[id]` | Stream payload shapes are **not** interchangeable. `debate.round` carries `bull_summary`/`bear_summary`/`round`/`of` and `debate.verdict` carries `research_manager` — not the `argument`/`winner`/`rationale` keys assumed. Every debate round silently rendered as an ellipsis. | Per-event-type rendering; verified against the real `analysis_events` payload keys in Postgres. |

## Open / deferred

| # | Where | Issue | Note |
|---|---|---|---|
| A | `app/globals.css` | Tenant white-labelling injects legacy token names (`--ground`, `--ink`, `--steel`, `--gold`) that no longer exist. Stored palettes are **inert, not wrong**. | Needs remapping onto Harmony semantic tokens. Tracked in-file. |
| B | pages not yet ported | Surfaces still carrying Tailwind class names render unstyled until rebuilt. | Expected on this branch; resolves as each surface lands. |
| C | `test_nav_routes.py` | Asserts the old PS-C nav groups. | Rewrite for the Harmony rail once all surfaces land. |
| D | `docs/qa-matrix.md`, `docs/nav-route-map.md` | Describe the retired PS-C nav. | Re-walk and rewrite at the end. |

## Environment gotchas (not product bugs)

- **Never run `next build` while the dev server is live.** It overwrites `.next`; the dev CSS chunk then 404s and every page renders unstyled — which looks exactly like a broken stylesheet. Use `npx tsc --noEmit` for typechecks.
- The Docker `web` container holds port 3000. Stop it (`docker compose stop web`) before running the dev server, or CORS/CSP origins will not match.
