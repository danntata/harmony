#!/usr/bin/env bash
# Scan TRACKED files for credential shapes.
#
# Ported from DanOS. Harmony already runs gitleaks over full history in CI, so
# this is not the only net — it is the one that runs in under a second, offline,
# before a commit exists. CI catches it after you have pushed; this catches it
# before you have.
#
# It scans `git ls-files` rather than the working tree, deliberately: .env,
# backups/ and .venv are gitignored, and reporting findings there would produce
# output nobody can act on while training everyone to ignore the output.
#
# Patterns are SHAPES, not a wordlist. "password" in a comment is fine; forty
# hex characters assigned to something called PASSWORD is not.

set -euo pipefail

RED=$'\033[0;31m'; GREEN=$'\033[0;32m'; YELLOW=$'\033[0;33m'; NC=$'\033[0m'
FOUND=0

report() {
  FOUND=$((FOUND + 1))
  printf '%s✗ %s%s\n' "$RED" "$1" "$NC"
  printf '%s\n' "$2" | sed 's/^/    /'
}

# Files where a long random-looking string is legitimate and expected.
EXCLUDE_RE='^(.*\.lock|pnpm-lock\.yaml|.*\.min\.js|scripts/scan-secrets\.sh)$'

files() { git ls-files | grep -Ev "$EXCLUDE_RE" || true; }

# `.env.example` and `compose.yaml` exist to hold `NAME=placeholder` pairs, so
# the generic assignment rule matches them by design and cannot tell a
# documented default from a pasted key. They are exempt from THAT rule only —
# every vendor-prefix rule (sk-, sk-ant-, AKIA, xox, PRIVATE KEY, argon2) still
# runs against them, which is what would actually catch a real key landing in
# either file. An inline `harmony:allow-secret` marker is not used here because
# a trailing comment in an env file rides into the copied `.env`, and a stray
# suffix on SECRET_ENCRYPTION_KEY breaks the base64 decode rather than being
# cosmetic.
GENERIC_EXCLUDE_RE='^(\.env\.example|compose\.yaml)$'

scan() {
  # `if`, not `[[ ... ]] && report`. The && form returns 1 when there is nothing
  # to report, and under `set -e` that ends the script silently on a CLEAN scan
  # — a secret scanner that exits early and quietly on success is the worst
  # possible version of this file.
  local label="$1" pattern="$2" ci="${3:-}"
  local hits
  if [[ "$ci" == "-i" ]]; then
    hits=$(files | xargs -r grep -IniE "$pattern" 2>/dev/null || true)
  else
    hits=$(files | xargs -r grep -InE "$pattern" 2>/dev/null || true)
  fi

  # A line may exempt itself with `harmony:allow-secret`. .env.example ships
  # documented dev defaults that are shaped like credentials on purpose, and
  # weakening the pattern until those stop matching would blind the scanner to
  # a real key pasted into that same file. The marker keeps every exception
  # visible and greppable.
  hits=$(printf '%s\n' "$hits" | grep -v 'harmony:allow-secret' || true)

  if [[ -n "$hits" ]]; then
    report "$label" "$hits"
  fi
}

echo ""
echo "Secret scan  ($(files | wc -l | tr -d ' ') tracked files)"
echo "──────────────────────────────────────"

# Vendor API keys with distinctive prefixes. Harmony stores provider keys
# encrypted in tenant_provider_keys; none of these should ever be in the repo.
scan "OpenAI/Anthropic-style API key" '\b(sk-[A-Za-z0-9_-]{20,}|sk-ant-[A-Za-z0-9_-]{20,})'
scan "AWS access key id" '\bAKIA[0-9A-Z]{16}\b'
scan "Slack token" '\bxox[baprs]-[A-Za-z0-9-]{10,}'
scan "Private key block" '-----BEGIN [A-Z ]*PRIVATE KEY-----'
scan "Telegram bot token" '[0-9]{8,10}:AA[A-Za-z0-9_-]{30,}'

# Password hashes. The dump that reached this repo's history carried the users
# table, and argon2 is what that column holds — so this is the exact shape of
# the incident that made this file worth having.
scan "Password hash" '\$(argon2(id|i|d)|2[aby]|scrypt)\$'

# A Postgres DSN carrying a real password rather than an interpolation.
# Excluding `$` is deliberate: `postgres://u:${PG_PASSWORD}@db` is an
# interpolation, not a leak. A literal password is.
scan "Postgres DSN with inline password" \
  'postgres(ql)?://[A-Za-z0-9_.-]+:[^@/$[:space:]]{8,}@'

# A long blob ASSIGNED to something that sounds like a credential. The
# assignment is what makes it a finding: a bare hash in a comment is not.
generic_hits=$(files | grep -Ev "$GENERIC_EXCLUDE_RE" | xargs -r grep -IniE \
  '(password|passwd|secret|token|api_?key|encryption_?key)[[:space:]]*[=:][[:space:]]*["'"'"']?[A-Za-z0-9+/_-]{24,}' \
  2>/dev/null | grep -v 'harmony:allow-secret' || true)
if [[ -n "$generic_hits" ]]; then
  report "Credential-shaped assignment" "$generic_hits"
fi

# .env must never be tracked, whatever it happens to contain today.
if git ls-files --error-unmatch .env >/dev/null 2>&1; then
  report ".env is TRACKED" "It holds JWT_SECRET and SECRET_ENCRYPTION_KEY. Remove it: git rm --cached .env"
fi

# The incident this file exists for. A 1.8MB pg_dump including the users table
# and its argon2 hashes was committed before backups/ was gitignored, and rode
# the branch until it was caught on the first push. A .gitignore rule does not
# retroactively untrack anything, so check rather than assume.
if [[ -n "$(git ls-files backups/ 2>/dev/null)" ]]; then
  report "backups/ is TRACKED" \
    "$(git ls-files backups/)
    A dump holds the users table. Untrack it AND treat the contents as leaked."
fi

# Dumps anywhere else under a different name.
dumps=$(git ls-files | grep -EI '\.(dump|sql\.gz|tar\.gz)$' | grep -vE '^infra/migrations/' || true)
if [[ -n "$dumps" ]]; then
  report "database dump committed" "$dumps"
fi

echo "──────────────────────────────────────"
if [[ $FOUND -eq 0 ]]; then
  printf '%s✓ clean%s\n\n' "$GREEN" "$NC"
  exit 0
fi

printf '%s%d finding(s)%s\n' "$RED" "$FOUND" "$NC"
printf '%sIf a real credential is in history, rotating it is the fix.%s\n' "$YELLOW" "$NC"
printf '%sRemoving the line does not un-leak it.%s\n\n' "$YELLOW" "$NC"
exit 1
