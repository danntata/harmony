#!/usr/bin/env bash
# Nightly Postgres backup (release-gate: improvement #2).
#
# We chaos-test every process dying but had no data-loss story. This closes
# that: a custom-format dump (compressed, selective-restore capable) written to
# a mounted path, with a retention window and an integrity check on every run.
#
# Restore is documented and rehearsed in docs/backup-restore.md — a backup that
# has never been restored is a hope, not a backup.
#
# Usage:  infra/scripts/backup.sh [destination-dir]
# Cron:   0 2 * * *  /path/to/infra/scripts/backup.sh /var/backups/harmony

set -euo pipefail

DEST="${1:-${HARMONY_BACKUP_DIR:-./backups}}"
KEEP_DAYS="${HARMONY_BACKUP_KEEP_DAYS:-14}"
STAMP="$(date +%Y%m%d-%H%M%S)"
FILE="${DEST}/harmony-${STAMP}.dump"

mkdir -p "${DEST}"

echo "[backup] dumping to ${FILE}"

# The dump is written and VERIFIED inside the container, then streamed out.
#
# Why not dump straight to the host and verify with `pg_restore --list -`:
# a custom-format archive is not readable from a pipe — pg_restore has to seek,
# and fails with "did not find magic string in file header". Verifying a piped
# dump therefore fails on every run, which (before this was caught) made the
# script delete each perfectly good backup and exit 1. Verify a real file.
TMP="/tmp/harmony-${STAMP}.dump"

docker compose exec -T postgres sh -c "
  set -e
  pg_dump -U harmony -d harmony --format=custom --no-owner -f '${TMP}'
  pg_restore --list '${TMP}' > /dev/null
" || {
  echo "[backup] FAILED: dump or verification did not succeed" >&2
  docker compose exec -T postgres rm -f "${TMP}" 2>/dev/null || true
  exit 1
}

docker compose exec -T postgres cat "${TMP}" > "${FILE}"
docker compose exec -T postgres rm -f "${TMP}"

if [ ! -s "${FILE}" ]; then
  echo "[backup] FAILED: nothing was written to ${FILE}" >&2
  rm -f "${FILE}"
  exit 1
fi

SIZE="$(du -h "${FILE}" | cut -f1)"
echo "[backup] ok — ${SIZE}"

# Retention. -mtime is whole days; keep the window generous rather than tight.
find "${DEST}" -name 'harmony-*.dump' -type f -mtime "+${KEEP_DAYS}" -print -delete

COUNT="$(find "${DEST}" -name 'harmony-*.dump' -type f | wc -l | tr -d ' ')"
echo "[backup] ${COUNT} backup(s) retained in ${DEST}"
