# Backup & restore

A backup that has never been restored is a hope, not a backup. This document
is the procedure *and* the rehearsal record.

## Taking a backup

```bash
infra/scripts/backup.sh /var/backups/harmony
```

Custom-format (`pg_dump --format=custom`) so `pg_restore` can do selective and
parallel restores; plain SQL cannot. Every run is verified by listing the dump
with `pg_restore --list` — a dump that cannot be read fails the job immediately
rather than during an incident.

Nightly cron on the VPS:

```
0 2 * * * cd /opt/harmony && infra/scripts/backup.sh /var/backups/harmony >> /var/log/harmony-backup.log 2>&1
```

Retention defaults to 14 days (`HARMONY_BACKUP_KEEP_DAYS`).

## Restoring

The database is under RLS with a separate owner (`harmony`) and app role
(`harmony_app`). Restore as the **owner**, then let the app reconnect.

```bash
# 1. Stop everything that writes.
docker compose stop api worker worker-validation

# 2. Drop and recreate the schema. --clean on its own leaves orphaned
#    objects when the dump predates a migration; a fresh schema does not.
docker compose exec -T postgres psql -U harmony -d harmony \
  -c 'DROP SCHEMA public CASCADE; CREATE SCHEMA public;'

# 3. Restore.
docker compose exec -T postgres pg_restore -U harmony -d harmony --no-owner < backups/<file>.dump

# 4. Bring the app back.
docker compose up -d api worker worker-validation
```

**Do not** run `alembic upgrade head` before the restore: the dump carries its
own schema at the version it was taken. Run migrations *after*, so any newer
revisions apply on top.

## Rehearsal record

| Date | Dump | Before | After | RTO | Result |
|---|---|---|---|---|---|
| 2026-07-26 | `harmony-20260726-223710.dump` (772K, 327 entries) | 82 analyses | 82 analyses | **33s** | ✅ pass |
| 2026-07-27 | `harmony-20260727-103837.dump` (380K) | 142 analyses / 395 users / 138 tenants | identical | **27s** | ✅ pass |

The second run was the tail of the fresh-deploy drill (`docs/fresh-deploy.md`):
the volumes had been destroyed and the stack rebuilt from empty, so the restore
put the working data back onto a database that had never held it. Row counts
matched exactly across all four tables checked.

The drill was not a dry run. `DROP SCHEMA public CASCADE` removed all 38
tables — `analyses` genuinely returned *relation does not exist* — and the
database was rebuilt from the dump alone. Afterwards every read surface
answered 200 (`/dashboard`, `/journey`, `/research/XAUUSD`, `/portfolios`,
`/lab/backtests`, `/admin/integrations`) and login still worked, so the
restore is verified functionally and not only by row count.

**RTO is 33 seconds** at this data volume, measured from stopping the writers
to a healthy `/healthz`. It will grow with the database; re-measure when the
dump passes ~100MB.

### A bug this drill caught

The first version of `backup.sh` verified the dump with
`pg_restore --list /dev/stdin < file`. A custom-format archive **cannot be
read from a pipe** — pg_restore has to seek, and fails with *"did not find
magic string in file header"*. The check therefore failed on every run, and
the script's own error path deleted the perfectly good backup and exited 1.

It now dumps and verifies inside the container against a real file, then
streams the result out. This is exactly the class of failure a rehearsal
exists to find: the backup job would have reported failure nightly while
silently destroying every backup it took.
