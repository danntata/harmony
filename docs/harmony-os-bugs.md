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

| 10 | `strategy_hub.py` | `save_conversation_spec` splatted `_EDITABLE` while also passing `title`/`summary`/`needs_review` explicitly — a duplicate keyword argument at runtime. | Explicit keys excluded from the splat. |
| 11 | `strategy_hub.py` | The extractor can return a taxonomy token in `direction_bias` (the stub emits `level_type`), so the agent read back "level_type bias". | The reply only restates a bias when it is actually a direction. |
| 12 | `nav-config.tsx` | The rail regroup dropped `/markets` entirely, silently breaking PS-B's contract that flipping the runtime flag restores it without a deploy. Caught by the crawler test. | Re-added under Workspace, flag-gated. |
| 13 | `test_nav_routes.py` | The markets assertion required `href` and `flag` on the **same line** — a formatting coincidence, not the contract. | Asserts against the surrounding entry block. |

| 14 | `test_fuzz_flow.py` | The fuzz suite throws malformed bodies at **every** write route including `/v1/admin/branding`, and a malformed-but-valid body lands. That corrupted tenant-wide config and broke `test_branding_roundtrip` in a full-suite run — a failure I introduced. | Shared tenant settings are snapshotted before the fuzz and restored in a `finally`. |
| 15 | `test_shadow_flow.py` | Asserted the journal-complete notification in a single read, but the worker dispatches it asynchronously. Under full-suite load the worker is saturated and it had not arrived — a latent race the heavier suite exposed. | Polls with a timeout instead of asserting once. |
| 16 | `infra/scripts/backup.sh` | Verified the dump with `pg_restore --list /dev/stdin`. A custom-format archive **cannot be read from a pipe** — pg_restore must seek and fails with *"did not find magic string in file header"*. The check failed on every run, and the script's error path then **deleted the perfectly good backup and exited 1**. | Dumps and verifies inside the container against a real file, then streams the result out. Caught only by actually running the drill. |

## Open / deferred

| # | Where | Issue | Note |
|---|---|---|---|
| A | `app/globals.css` | Tenant white-labelling injects legacy token names (`--ground`, `--ink`, `--steel`, `--gold`) that no longer exist. Stored palettes are **inert, not wrong**. | Needs remapping onto Harmony semantic tokens. Tracked in-file. |
| B | `/settings/notifications`, `/settings/security`, and the `AlphaZoo` / `DemoPortfolio` / `SessionClock` / `AssetBadge` / `ConvictionDial` components | Still carry Tailwind class names, so they render unstyled. Settings is reachable from the ⌘K palette (aliased under Admin); the components are only used by surfaces already ported, where they appear as unstyled fragments. | Last porting work. Not blocking — no rail entry leads to them. |
| C | `docs/qa-matrix.md`, `docs/nav-route-map.md` | Describe the retired PS-C nav. | Re-walk and rewrite. |
| D | `apps/api/tests/*` | Integration suites were not re-run after the front-end rebuild. The API contracts were not changed, but `test_hardening_flow` asserts web CSP/disclaimer text and should be re-run. | Run the full integration suite before deploy. |
| E | Strategy Studio | The monthly-returns heatmap from the mockup's tearsheet is not built — it needs aggregation over the VT trade log. The conversation, draft spec and save flow are complete. | Follow-up. |

## Environment gotchas (not product bugs)

- **Never run `next build` while the dev server is live.** It overwrites `.next`; the dev CSS chunk then 404s and every page renders unstyled — which looks exactly like a broken stylesheet. Use `npx tsc --noEmit` for typechecks.
- The Docker `web` container holds port 3000. Stop it (`docker compose stop web`) before running the dev server, or CORS/CSP origins will not match.
