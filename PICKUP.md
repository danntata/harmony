# Pick-up — Harmony Capital

Everything needed to resume this project on another machine. Written
2026-07-27, at the end of the Harmony OS front-end rebuild.

Read this file, then `TASKS.md` for the phase plan and `docs/harmony-os-bugs.md`
for what is known broken.

---

## 1. What this is

A white-label, multi-tenant AI hedge-fund SaaS. It wraps three engines:

| Engine | Role | Where |
|---|---|---|
| **TradingAgents** | multi-agent LLM analysis (12 agents, debate → verdict) | `packages/engine` |
| **Vibe-Trading** | quant validation sidecar — every signal gets a second opinion | `vibetrading` container |
| **Fincept Terminal** | operator deck, reached over MCP | `fincept` + `operator-api` |

**The one hard rule: no live-money execution ships.** Demo/paper only,
everywhere, including automation. This is test-asserted — `test_operator_flow`
proves the MCP tool surface contains no order-placing capability.

Everything runs in Docker. There is no "run it locally without compose" path.

---

## 2. Getting the stack up on a new machine

```bash
git clone https://github.com/danntata/harmony.git && cd harmony
git checkout feat/harmony-os-frontend        # ← the work is here, not on main
cp .env.example .env                          # set the two secrets below
docker compose up --build -d
```

**`main` is stale.** Everything since the walking skeleton lives on
`feat/harmony-os-frontend` (38 commits ahead). Open a PR when you are ready
to merge; nothing depends on merging first.

> **Never commit a database dump.** `backups/` is gitignored, but a dump was
> committed in `6df4105` *before* that rule existed, and it rode along in the
> branch — a full 1.8MB archive including the `users` table with argon2
> hashes. It was caught on the first push attempt and stripped from history
> (2026-08-28) before anything reached GitHub. A `.gitignore` rule does not
> retroactively untrack a file: check `git ls-files backups/` if you ever add
> one back.

**Use `--build`.** `docker compose up -d` silently reuses stale images; that
cost an hour once when five web routes 404'd against an image built before
those pages existed, which looks exactly like missing routes. `make up`
already passes `--build`.

Then open the app and **register** — the first account on a fresh deployment
becomes its admin. No seed script needed, no default password anywhere. Add
provider keys through **Admin → Integrations**; the page states which consumer
reads each key and whether it is required, conditional or optional.

### The only two `.env` values that matter

| Variable | Why |
|---|---|
| `JWT_SECRET` | Signs sessions. Default is `dev-only-secret-change-me`. |
| `SECRET_ENCRYPTION_KEY` | AES-GCM key for stored provider credentials. Default is base64 of thirty-two zeroes. |

Everything else has a working default or belongs on the Integrations page.

### Python environment (for tests only)

```bash
python3 -m venv .venv
.venv/bin/pip install -e packages/core -e packages/engine -e apps/api pytest
```

That gives **130 passed, 1 skipped**. The skip is
`packages/engine/tests/test_real_contract.py`, which needs the real
`tradingagents` package — install it (`ENGINE_REAL=1` territory) to get the
full 135. Verified from a clean venv on 2026-07-27.

### Verify it works

```bash
make skeleton-check     # auth + a stub analysis streaming end to end
make healthcheck        # is the stack serving THIS working tree?
```

`skeleton-check` proves one happy path. `healthcheck` answers the question that
path cannot: it catches a crashlooping service (via `RestartCount` — compose
prints "Up Less than a second" for a container dying in a loop, so the status
column cannot see it), a container you rebuilt but never recreated, and an
image built from different source — including a build that **failed**, leaving
the previous image serving happily.

That last one compares a content fingerprint baked into each image at build
time against `scripts/source-fingerprint.sh` over the working tree, so use
`make up` rather than a bare `docker compose up --build -d`: the Makefile
exports `HARMONY_SOURCE_FP`, and without it images are labelled `unknown` and
the check can only warn.

It skips `fincept` by default and says so — see §8. `HARMONY_HEALTHCHECK_SKIP`
overrides.

```bash
make scan-secrets       # credential shapes in tracked files, offline, <1s
```

---

## 3. Repo shape

```
apps/
  api/          FastAPI. Routers in src/harmony_api/routers/. Tests in tests/.
  web/          Next.js 15 App Router. This is where the rebuild happened.
  worker/       arq worker: runs analyses, validation, notifications, canary.
  operator-api/ MCP server for the Fincept deck. Publishes no ports.
packages/
  core/         models, db, RLS session, market data, execution, retention
  engine/       TradingAgents bridge + StubRunner. NOTHING else imports TradingAgents.
infra/
  docker/       Dockerfiles
  migrations/   alembic, at 0026
  scripts/      backup.sh
docs/           29 files — see §7
```

### Architectural rules that are load-bearing

1. **Engine isolation.** TradingAgents imports live only in `packages/engine`.
   Everything else talks to it through the event taxonomy.
2. **Tenancy is data, not code.** Postgres RLS on every tenant table. The app
   role (`harmony_app`) is *not* a superuser — superusers bypass RLS.
3. **Vibe-Trading is server-to-server only.** Never publicly exposed.
4. **SSE contract:** subscribe per event type, dedupe by `seq`, close on any
   terminal `analysis.*`. Replay comes from Postgres, live from Redis.

---

## 4. Where the work stands

### Done and green

- Phases 0, 2–12, the FX/VT/FIN/SIH addenda, and the PS-A→PS-F polish addendum.
- **The Harmony OS front-end rebuild** — the whole app rebuilt against the
  mockup in `docs/mockups/A-billionaire-yacht`, as one design system.
  Tailwind is gone from the app UI.
- Pre-deployment release gate: backup/restore drill, production canary,
  per-suite test tenants, fresh-deploy drill.

**Test state:** 112 integration + 135 unit, all passing. `tsc --noEmit` clean.
(135 unit assumes `tradingagents` installed; without it, 130 pass and the
real-engine contract test skips — see §2.)

### Not done — the real remaining work

**Phase 1 engine tail** is the big one. It is blocked on API credits, not on
code:

- [!] LangGraph `astream_events` → our event taxonomy. *Bridge implemented,
  contract tests pass, wiring verified end-to-end including a clean
  `analysis.failed` on the billing error. Unblock: add credits at
  console.anthropic.com, run one NVDA analysis, confirm per-agent streaming.*
- [ ] Checkpoint resume (kill the worker mid-run, it resumes from last node)
- [ ] Real token/cost accounting into `analysis_costs`
- [ ] Decision-log ingestion (reflection rows on a second run)
- [ ] Failure taxonomy with typed `analysis.failed` + retry policy

**Phase 13 is deployment**, and the gate for it is now clear (see §6).

---

## 5. The front-end, in enough detail to work on it

### Design system

Three stylesheets, load order fixed in `app/layout.tsx` and it matters:

```
harmony.css  →  harmony-material.css  →  globals.css
```

- **`harmony.css`** — the whole system: tokens, base, layout, primitives,
  components, and its own utility layer (276 class names: `.row`, `.col-*`,
  `.g-*`, `.gap-*`, `.t-*`, `.dim`, `.truncate`, `.scroll-y`…). Ported
  verbatim from the mockup.
- **`harmony-material.css`** — the commissioned treatment: glossy obsidian
  ground with a gold radial light, glass on rail/topbar/palette/sheets,
  neumorphic depth on controls. **Data surfaces are explicitly matte** —
  tables, charts, heatmaps, meters. A figure a principal acts on needs hard
  edges.
- **`globals.css`** — a bridge, nothing more. It maps the self-hosted font
  variables onto `--font-sans/serif/mono`. **It must never redeclare a Harmony
  token**; an earlier version declared `--border/--gain/--loss` with
  light-theme values and, loading last, silently overrode the design system.

`/style-guide` renders every token and component. Use it.

### Navigation

`components/harmony/nav-config.tsx` is the rail as data: 5 groups, 12 entries,
plus `aliases` (absorbed surfaces), `BARE_ROUTES` (render outside the shell),
and `DRILL_IN`. `docs/nav-route-map.md` is the current map. **`docs/qa-matrix.md`
describes the retired PS-C nav** and is headed as superseded — its behaviours
still hold, its control locations do not.

Absorbed routes now `redirect()`: `/ideas`→`/journey`, `/portfolio` and
`/watchlist`→`/dashboard`, `/shadow`→`/performance`, `/lab`→`/strategy-hub`.

### White-labelling

`lib/brand.ts` maps a stored tenant palette onto Harmony tokens. One brand
colour derives all six accent tokens through `color-mix`, because a tenant
setting `--accent` alone would otherwise keep a gold hover state — the control
changes colour and its own hover does not, which reads as a bug.

- `--gold` → `--accent`, `--steel` → `--info`.
- `--ground` / `--ink` are **deliberately not mapped**: the app is dark-only
  and every contrast ratio is computed against `--bg`, so honouring a stored
  light ground would produce unreadable pages.
- A tenant may set the accent and the two P&L colours. Nothing else. Values
  must match a colour grammar — enforced server-side *and* in the shell,
  because this was a stored CSS-injection hole (`red;}body{display:none`
  passed the old validation and went straight into a `<style>` block).

### Traps that have already cost time

- **Never render a falsy expression in `<head>`.** `{"" && …}` puts an empty
  text node there, browsers strip head text nodes at parse time, the hydration
  mismatch crashes React and drops *every stylesheet*. Debugged 2026-07-16.
- **Never run `next build` while the dev server is live.** It overwrites
  `.next`; the dev CSS chunk then 404s and every page renders unstyled —
  identical in appearance to a broken stylesheet. Use `npx tsc --noEmit`.
- **The Docker `web` container owns port 3000.** Stop it before running a dev
  server, or CORS/CSP origins will not match.
- **`.table__sub` is inline.** A missing `{" "}` produced `NVDAUnassigned`.
- **Stream payloads are not interchangeable.** See §5.1.

### 5.1 The Command Center transcript

Worth understanding before touching `app/command-center/[id]/page.tsx`, because
it is the least obvious code in the app.

A run is not a log. It is twelve agents speaking once each in a fixed order,
and **they do not all speak in the same place**:

| agent | where its words live |
|---|---|
| analysts | `agent.reasoning` deltas, joined |
| bull / bear | `debate.round.bull_summary` / `.bear_summary`, per round |
| research manager | `debate.verdict.research_manager` — a *structure*, not prose |
| trader | reasoning deltas + `trade.proposal` |
| risk trio | one shared `risk.assessment` → one turn for the desk |
| portfolio manager | `decision.final.thesis_summary` |

Rendering the raw event list gave ~20 numbered steps of which four had text.
The page now builds a transcript: one turn per agent, in pipeline order,
grouped by team. `agent.started` produces no turn — liveness is the roster's
job on the right.

**Verify payload shapes against Postgres before trusting them.** This surface
has produced two bugs from assumed shapes:

```bash
docker compose exec -T postgres psql -U harmony -d harmony -c \
  "SELECT seq, event_type, left(payload::text,150) FROM analysis_events WHERE analysis_id='<id>' ORDER BY seq"
```

Note: **Fundamentals legitimately does not run on FX or metals** — no filings
exist. A `—` in the roster for XAUUSD is correct, not missing data.

---

## 6. Testing

Full detail in `docs/testing.md`. The essentials:

```bash
make test-py                                                    # unit tests, no stack
make seed                                                       # ← required before the next line
HARMONY_INTEGRATION=1 .venv/bin/python -m pytest apps/api/tests -q -rs
make release-gate                                               # everything, in order
```

Integration suites skip themselves without `HARMONY_INTEGRATION=1`.

**`make seed` is a prerequisite, not an option.** `test_admin_flow` logs in as
`admin@harmonycapital.dev` and asserts 200. That account does not exist on a
fresh database — §2's "no default password anywhere" is true of the *product*,
not of the suite. `make release-gate` now runs it for you; a bare pytest run
does not.

Expect **111 passed, 2 skipped** on a keyless clone, plus one failure in
`test_terminal_flow` if the `fincept` container is not running. Run with `-rs`:
the two skips are assertions that need a real Alpha Vantage key and say so.
A skip there means "this stack cannot prove it", not "this passed".

Note that `make skeleton-check` registers an account, so on a *virgin* stack it
takes the first-account-becomes-admin slot before you ever open the browser.
Harmless now, but it means a seeded stack has two admins.

### Per-suite tenants — read this before writing a test

`POST /v1/auth/register` puts every user in the **same default tenant**. That
is the product's scaffold until host-based resolution lands. Tenant-wide state
is not small: branding, feature flags, LLM config, execution caps and the
per-day counter, retention, notification templates and the daily cap, the
concurrency limit, the bench quota.

So **every suite provisions its own tenant**:

```python
from _tenants import provision_tenant
TENANT = provision_tenant("myfeature")      # module level; lazy, costs nothing

def _register() -> str:
    return TENANT.token()                    # was: POST /v1/auth/register
```

`TENANT.member()` when you need the email too (MailHog searches, GDPR
assertions). `TENANT.admin_token` for admin routes.

**Four places stay on the default tenant on purpose**, each for a product
reason stated in place: `test_admin_flow` and half of `test_flags_flow`
(`/v1/public/theme` resolves `DEFAULT_TENANT_ID`), `test_operator_flow` (the
deck is pinned to `OPERATOR_TENANT_ID` at container start), and
`test_journey_flow` (reads a board that must be non-empty).

This change exposed three tests that had been **passing on borrowed state** —
the most instructive being an automation test that asserted a 422 track-record
gate but never reached it, because enabling a cohort first needs demo execution
on, and another suite had already enabled it. Shared state does not just cause
flakes; it lets tests pass without testing anything.

### Cleaning up after a run

Suites leave real tenants and users behind. To restore demo state:

```bash
docker compose exec -T postgres psql -U harmony -d harmony -c "BEGIN; DELETE FROM tenants WHERE id <> '00000000-0000-0000-0000-000000000001'; DELETE FROM users u WHERE NOT EXISTS (SELECT 1 FROM memberships m WHERE m.user_id = u.id); DELETE FROM analyses WHERE ticker <> 'XAUUSD'; COMMIT;"
```

### Backup and restore

`infra/scripts/backup.sh [dir]`. Restore is documented **and rehearsed** in
`docs/backup-restore.md` — two drills recorded, RTO 33s and 27s, the second
onto a database that had been destroyed and rebuilt from empty.

---

## 7. Documentation map

| File | What it is |
|---|---|
| `TASKS.md` | The phase plan. 834 lines. The source of truth for what is next. |
| `docs/01`–`12` | Architecture, schema, API, frontend, journeys, monorepo, docker, engine, analytics, notifications, roadmap, security |
| `docs/testing.md` | Test layers, per-suite tenants, cleanup |
| `docs/fresh-deploy.md` | Deploy procedure **and** the rehearsal record |
| `docs/backup-restore.md` | Restore procedure **and** two rehearsal records |
| `docs/harmony-os-bugs.md` | **27 fixed bugs with their causes**, plus what is still open |
| `docs/nav-route-map.md` | Current rail/route map |
| `docs/qa-matrix.md` | Superseded — describes the retired PS-C nav |
| `apps/web/PRODUCT.md` | What each surface is for |

`docs/harmony-os-bugs.md` is the highest-value file for a new session. Several
entries are bugs that hid behind other bugs.

---

## 8. Known open items

| # | What | Note |
|---|---|---|
| C | `docs/qa-matrix.md` describes the retired nav | Headed as superseded. A fresh element-by-element walk belongs with the next release gate. |
| F | `app/markets/page.tsx` is the last Tailwind surface | Flag-gated off, unreachable, renders unstyled if enabled. Port it or retire it **before that flag is ever flipped on**. `SessionClock` and `Disclaimer` exist only for it. |
| — | Phase 1 engine tail | §4. Blocked on credits, not code. |
| — | One unexplained test failure | `test_branding_roundtrip_reflects_in_public_theme` failed once in a full run and did not reproduce across two subsequent full runs or any targeted run. It is alphabetically the first file, so nothing precedes it; `/v1/public/theme` has no caching. Cause unknown. The test now restores in a `finally`, so a failure can no longer leave the tenant renamed. |

---

## 9. Conventions worth keeping

- **Verify, don't assume.** Every payload shape in this codebase that was
  assumed rather than read has produced a bug. `psql` is right there.
- **Run the drill.** The backup script deleted every backup it took for weeks;
  only actually restoring found it. The deploy path could not onboard a first
  user; only actually deploying found it.
- **No invented numbers on a trading surface.** The mockup scores agents
  8.2/10 and shows P/E; we have neither, so we show measured tokens/cost/latency
  and the agent's own words. Where a provider is missing, the surface says so
  and links to Admin.
- **Commit messages explain the cause, not the change.** The diff shows what
  moved; the message should say why it was wrong.
