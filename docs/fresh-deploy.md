# Fresh deploy

Going from nothing to a working desk. This is the procedure *and* the
rehearsal record — the same discipline as `backup-restore.md`, for the same
reason: a deploy path that has never been walked is a guess.

## The procedure

```bash
git clone <repo> && cd harmony
cp .env.example .env          # set JWT_SECRET and SECRET_ENCRYPTION_KEY
docker compose up --build -d
```

That is the whole server-side procedure. Everything after it happens in the
browser:

1. Open the app and **register**. The first account on an unclaimed
   deployment becomes its admin (see below).
2. Go to **Admin → Integrations** and paste the keys you have. The page states
   which consumer reads each one and whether it is required, conditional or
   optional. Values are encrypted at rest; a stored value overrides the
   environment, so `.env` never needs a second edit.
3. Restart `worker` and `vibetrading` after adding engine keys — those two read
   provider env at process start, which the page says on each affected row.

No shell, no seed script, no `.env` editing beyond the two bootstrap secrets.

### `.env`: the two that actually matter

| Variable | Why |
|---|---|
| `JWT_SECRET` | Signs sessions. The default is `dev-only-secret-change-me`. |
| `SECRET_ENCRYPTION_KEY` | AES-GCM key for stored provider credentials. The default is base64 of thirty-two zeroes. |

Everything else has a working default or belongs on the Integrations page.

## First-run bootstrap

A freshly deployed stack has no tenant and no users. It used to answer
**503 — "default tenant missing — run the seed script"** on `/v1/auth/register`:
the web app served fine and nobody could get in until an operator shelled into
the container. That is the gap this drill was run to find.

`POST /v1/auth/register` now creates the default tenant when it is missing, and
grants **admin to the first account only**. Every later signup is an ordinary
member, asserted in `test_hardening_flow.py::
test_registration_does_not_grant_admin_once_a_tenant_is_claimed` — a regression
there would hand the desk to anyone who registers.

No admin is seeded with a default password. A shipped credential is a worse
exposure than a first-run window, and this way the founder's own password is
the only one that ever exists. **Register immediately after deploying**; until
you do, the deployment is claimable by whoever reaches it first.

`python -m harmony_api.seed` still exists and is still idempotent. It is now a
dev convenience (it also creates `admin@harmonycapital.dev`), not a deployment
step.

## Rehearsal record

**2026-07-27** — `docker compose down -v` removed all five volumes, so this
started from a genuinely empty database, not a reset one.

| Step | Time |
|---|---|
| `docker compose up -d` returns | 53s |
| every service answering (api, web, vibetrading health) | **79s** |
| database at 38 tables, alembic `0026` | automatic |

Migrations run from the api container's own entrypoint, so an empty database
needs no manual step. Verified `0 users / 0 tenants / 0 analyses` before
touching anything.

Then, through the browser and API only:

- register → **role `admin`**; second registration → **role `member`**
- Admin → Integrations lists **14 connectors** with required/conditional/
  optional levels and their current state
- all 20 authenticated read routes answer 200
- all 16 web routes answer 200
- one XAUUSD 4h analysis: **36 stream events**, status `completed`, and it
  became an idea on the Today surface
- `make skeleton-check`: auth + stub stream ok

**Time to a usable desk: 79 seconds plus one registration**, with prebuilt
images.

### Two things the drill caught

1. **The 503 above.** The deploy path had never been walked end to end, so
   nobody had noticed that a fresh stack cannot onboard its own first user.

2. **`docker compose up -d` reuses stale images.** Five routes (`/dashboard`,
   `/research`, `/command-center`, `/calendar`, `/style-guide`) 404'd against a
   `web` image built before those pages existed. Nothing was wrong with the
   code — but it is exactly how a real deploy goes wrong, and the 404s look
   identical to missing routes. **Use `docker compose up --build -d`**
   (`make up` already does).

### Restore, re-measured

The drill ended by restoring the pre-drill dump: **RTO 27s** (33s at the
2026-07-26 rehearsal, at roughly double the data volume). Row counts matched
exactly. See `backup-restore.md`.
