# Navigation route map (PS-C)

The IA pass: every route in `apps/web/app`, mapped into ~6 nav groups. Nothing
is orphaned; nothing is deleted. Grouping — not deletion — is where the leanness
comes from (the only retirement is `/markets`, PS-B).

## Groups → routes

| Group | Routes (label → path) | Notes |
|---|---|---|
| **Trade Desk** | Dashboard → `/` · Ideas → `/ideas` · Portfolio → `/portfolio` · Watchlist → `/watchlist` | The day-to-day desk. `/` is the analyze-and-overview home. |
| **Pipeline** | Autonomy → `/autonomy` · *(Journey board → `/journey`, PS-E)* | Where TradingAgents → Vibe-Trading → operator runs. Command Center (`/command-center/[id]`) and Validation (`/validation/[signalId]`) are drill-in destinations reached from Ideas/signals, not top-level nav. |
| **Research** | Strategy Hub → `/strategy-hub` · Lab → `/lab` | Research (`/research/[ticker]`) and Mission Control (`/mission-control/[scanId]`) are drill-in-only (per-instrument / per-scan), reached from cards and search, not top-level nav. |
| **Insight** | Performance → `/performance` · Shadow → `/shadow` | Outcome + attribution surfaces. |
| **Terminal** | Terminal → `/terminal` | The Fincept operator deck. Admin-only. |
| **Operate** | Admin → `/admin` · Notifications → `/settings/notifications` · Security → `/settings/security` | Admin-only for Admin; settings for all signed-in users. |

### Not in nav (by design)

| Route | Why | Reached from |
|---|---|---|
| `/markets` | Retired (PS-B) — market overview lives in the Terminal | pointer page only; nav entry gated behind the `markets` flag |
| `/research/[ticker]` | Per-instrument detail | instrument cards, watchlist, search, ⌘K |
| `/command-center/[id]` | Per-run operator view | Ideas / run rows |
| `/mission-control/[scanId]` | Per-scan escalation view | Scanner escalate |
| `/validation/[signalId]` | Per-signal VT validation | signal rows |
| `/login` | Pre-auth | unauthenticated redirect |
| `/legal` | Footer disclosure | footer link |

## Old → new (bookmark preservation)

Every pre-existing top-level URL is unchanged — the regroup is presentational
(grouped dropdowns / sections), not a URL migration. So **all bookmarks resolve
as-is**; no redirects are required for existing routes.

| Old URL | New URL | Redirect? |
|---|---|---|
| `/` | `/` | no (same) |
| `/ideas` | `/ideas` | no |
| `/portfolio` | `/portfolio` | no |
| `/watchlist` | `/watchlist` | no |
| `/strategy-hub` | `/strategy-hub` | no |
| `/lab` | `/lab` | no |
| `/performance` | `/performance` | no |
| `/shadow` | `/shadow` | no |
| `/autonomy` | `/autonomy` | no |
| `/terminal` | `/terminal` | no |
| `/admin` | `/admin` | no |
| `/settings/notifications` | `/settings/notifications` | no |
| `/settings/security` | `/settings/security` | no |
| `/markets` | `/markets` (pointer when flag off) | no (route kept, content gated) |

Because no path changed, the "every pre-existing bookmark resolves" DoD is met
without redirect rules. Future path changes (e.g. a `/journey` index in PS-E)
would add rows here.

## Both dedupe-flag states

- **markets flag OFF (default):** Trade Desk / Pipeline / Research / Insight /
  Terminal / Operate render; no Markets entry anywhere. `/markets` serves the
  pointer.
- **markets flag ON:** an extra "Markets" entry appears under **Insight**
  (its natural home — market overview); `/markets` renders fully.

Both states are exercised by `apps/web` nav rendering and asserted server-side
by `apps/api/tests/test_flags_flow.py`.

## Dead-link check

`apps/web/tests` includes a crawler check (`nav.spec` / a route-existence
assertion) that every `href` the grouped nav emits resolves to a real
`app/**/page.tsx` (or a documented drill-in), and that no group is empty. See
the PS-C nav implementation commit for the check.
