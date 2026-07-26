# Navigation route map — Harmony OS

Supersedes the PS-C map. The rail is defined once, as data, in
`apps/web/components/harmony/nav-config.tsx`; the ⌘K palette and the crawler
test (`packages/core/tests/test_nav_routes.py`) both read it, so they cannot
drift from each other.

## The rail — 5 groups, 12 entries

| Group | Entry | Route | Notes |
|---|---|---|---|
| **Workspace** | Today | `/` | Triage: what needs you |
| | Dashboard | `/dashboard` | The book |
| | Performance | `/performance` | +Shadow as a tab |
| | Markets | `/markets` | **Flag-gated** (`markets`, default off) |
| **Intelligence** | Command Center | `/command-center` | Index + per-run stream |
| | Strategy Studio | `/strategy-hub` | NL composer + saved specs |
| | Research | `/research` | Index + per-instrument file |
| **Pipeline** | Signal Journey | `/journey` | Board + list (absorbs Ideas) |
| | Autonomy | `/autonomy` | Kill switch + cohorts |
| **Planning** | Calendar | `/calendar` | Catalysts + signal expiries |
| **Operate** | Terminal | `/terminal` | Fincept deck (admin) |
| | Admin | `/admin` | 8 sections (admin) |

## Absorbed surfaces — redirect, never 404

| Old route | Now | Why |
|---|---|---|
| `/ideas` | `/journey` | A board and a list are two readings of the same rows |
| `/portfolio` | `/dashboard` | Same question: where does the money stand |
| `/watchlist` | `/dashboard` | ditto |
| `/shadow` | `/performance` | Same question, different book |
| `/lab` | `/strategy-hub` | Described, saved, tested — one object |

Each keeps a route that `redirect()`s, so existing bookmarks resolve.

## Drill-ins — reached from cards and ⌘K, never the rail

`/research/[ticker]` · `/command-center/[id]` · `/validation/[signalId]` ·
`/mission-control/[scanId]`

## Outside the shell

`/login` and `/legal` render bare — navigation you cannot use yet is a dead
end. Declared in `BARE_ROUTES`.

## Reachability of absorbed surfaces

Nothing became unreachable. Every absorbed surface is declared as an `alias`
on its new owner in `nav-config.tsx`, so typing "Ideas", "Shadow", "Lab",
"Portfolio", "API keys" or "Settings" in ⌘K still finds it.
