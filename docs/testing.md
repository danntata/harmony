# Testing

Three layers, run in this order because each is cheaper than the next.

| Layer | Command | Needs |
|---|---|---|
| Unit (engine + core) | `make test-py` | nothing |
| Integration | `HARMONY_INTEGRATION=1 .venv/bin/python -m pytest apps/api/tests -q` | the compose stack, seeded |
| Real-provider smoke | `make smoke` | live API keys, spends money |

Integration suites skip themselves without `HARMONY_INTEGRATION=1`, so a bare
`pytest` run is safe anywhere.

## Provider keys, and what a keyless clone cannot prove

`.env.example` ships every provider key blank, so the documented fresh-clone
path (`cp .env.example .env`) produces a stack with no Alpha Vantage key. A few
assertions genuinely need one — that a key supplied through the environment
reports `source: "env"`, and that a satisfied data requirement does *not* trip
the STRICT degradation block.

Those assertions call `_requires_key("alpha_vantage")` and **skip with a
reason** rather than fail. Run with `-rs` to see what was skipped:

```bash
HARMONY_INTEGRATION=1 .venv/bin/python -m pytest apps/api/tests -q -rs
```

A skipped line there means "this stack cannot prove it", not "this passed".
Set the key in `.env` or through Admin → Integrations to activate them.

The split is deliberate: the keyless half of each behaviour — the catalog
listing, the admin lockout, the *blocking* side of the degradation matrix —
still runs unconditionally on a clean clone. Only the half that needs a real
provider steps aside.

## Per-suite tenants

**Every integration suite provisions its own tenant.** This is not tidiness; it
is the fix for a class of failure that cost two gate runs.

`POST /v1/auth/register` puts every new user into the same default tenant —
the product's scaffold until host-based tenant resolution arrives. So until
now, every suite shared one tenant, and tenant-wide state is not small:

- branding and theme tokens
- feature flags
- LLM config, debate rounds
- execution caps and the per-day execution counter
- retention
- notification templates and the daily notification cap
- the analysis concurrency limit
- the bench quota (per tenant, per day)

A suite writing any of those changed what every other suite read. Two failures
came from exactly this and were both patched at the symptom:

- `test_fuzz_flow` throws malformed bodies at every write route. One landed on
  `/v1/admin/branding` and stuck, breaking `test_branding_roundtrip`. The
  patch was a snapshot/restore of the shared settings.
- `test_flags_flow` took a 429 from the shared concurrency cap and carried a
  comment explaining why that was acceptable.

Neither was acceptable. A suite should not be able to observe another suite.

### Using it

```python
from _tenants import provision_tenant

TENANT = provision_tenant("shadow")      # module level, one per suite

def _register() -> str:
    return TENANT.token()                # was: POST /v1/auth/register
```

- `TENANT.token()` — a fresh member, never repeated.
- `TENANT.member()` — the same, as a `Member` with `.email` / `.user_id`
  / `.token`. Use this when a test needs the address (MailHog searches, GDPR
  export assertions) so the email and the token belong to one user.
- `TENANT.admin_token` — an admin **of that tenant**, so admin routes can be
  exercised without touching the seeded default admin.
- `TENANT.tenant_id` / `TENANT.admin.user_id` — for suites that seed rows
  directly with SQL.

Provisioning is lazy. The module-level call costs nothing; the container
round-trip happens the first time a suite asks for a token, so collecting
thirty modules does not open thirty tenants. Members are minted six at a time
because each `docker compose exec` costs about a second.

### The deliberate exceptions

Four places still touch the default tenant, each for a reason in the product
rather than in the test:

- **`test_admin_flow`** — `GET /v1/public/theme` resolves `DEFAULT_TENANT_ID`
  until host-based resolution lands, so the branding→public-theme roundtrip has
  to happen there.
- **`test_flags_flow`** is split. The flip→public-theme assertions use the
  default admin for the same reason; the launch-path test uses the suite's own
  tenant, and now that nothing else shares it, that test asserts the launch
  actually succeeds instead of tolerating a 429 from someone else's traffic.
- **`test_operator_flow`** — the operator deck is pinned to
  `OPERATOR_TENANT_ID` at container start, defaulting to the default tenant.
  Every signal `trigger_analysis` writes lands there, so reading it back needs
  a token for that tenant. A deployment binding, not a test choice.
- **`test_journey_flow`** reads the journey board and asserts it is non-empty,
  so it needs a tenant that already has signals. It writes no tenant config.

`test_notification_thread` borrows `test_execution_flow`'s tenant rather than
opening its own — the signal, the execution config and the notification
settings must all belong to one tenant for the thread to exist.

### What the change exposed

Isolating the suites made three tests fail that had been passing on borrowed
state. All three were the test's fault, not the product's:

- `test_automation_flow::test_gate_blocks_thin_cohorts_server_side` asserted a
  422 from the track-record gate, but enabling a cohort first requires demo
  execution to be on. It had been on — because *another* suite enabled it. In
  a clean tenant the endpoint 409s before reaching the gate, so the test never
  exercised the thing it claimed to. It now enables execution itself.
- `test_release_gate::test_security_broker_credentials_encrypted_at_rest` read
  `execution_configs LIMIT 1` with no tenant filter. Correct only while one
  tenant meant one row.
- `test_notification_thread` read the notification thread by email address
  while taking its token from elsewhere.

This is the argument for the change in one paragraph: shared state does not
just cause flakes, it lets tests pass without testing anything.

### Why it shells into the container

There is no API for creating a tenant, deliberately: tenants are provisioned by
an operator, not self-served. The rows go in through the `api` container, which
already holds the models, the database URL and the token-signing secret.

## Test data

Provisioned tenants leave rows behind. They are invisible to the app (RLS keeps
each tenant to itself) but they do accumulate in Postgres across runs. To see
what a suite run added:

```bash
docker compose exec -T postgres psql -U harmony -d harmony -c "SELECT slug, created_at FROM tenants ORDER BY created_at DESC LIMIT 20"
```

Slugs carry the suite prefix (`fuzz-`, `exec-`, `shadow-`…), so a stray row is
always traceable to the suite that made it.

To put a dev stack back to demo state after a suite run — one tenant, one
ticker, one user:

```bash
docker compose exec -T postgres psql -U harmony -d harmony -c "BEGIN; DELETE FROM tenants WHERE id <> '00000000-0000-0000-0000-000000000001'; DELETE FROM users u WHERE NOT EXISTS (SELECT 1 FROM memberships m WHERE m.user_id = u.id); DELETE FROM analyses WHERE ticker <> 'XAUUSD'; COMMIT;"
```

That clears every provisioned tenant and its users by cascade. The four suites
that legitimately use the default tenant also leave users behind there
(`adm-m-`, `tmpl-`, `skel-`, `iso-a-`, `bf-`, `claim-` prefixes); delete those
by prefix if a clean user list matters for a demo.
