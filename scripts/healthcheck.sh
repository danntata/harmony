#!/usr/bin/env bash
# Is this stack actually serving the code in this working tree?
#
# `make skeleton-check` proves one happy path end to end. It cannot tell you
# that a service is crashlooping, that a build failed and the previous image is
# still serving, or that you rebuilt and never recreated the container. All
# three happened here in one morning:
#
#   - `docker compose up --build -d` failed on one target and started NOTHING,
#     while the shell reported success.
#   - operator-api reported "Up Less than a second" between restarts, which
#     reads as healthy at a glance, and had never once started.
#
# DanOS calls this failure family "green while broken". This script is the
# harmony port of its answer.
#
# Exit 0 only when every check passes.

set -uo pipefail
cd "$(dirname "$0")/.."

RED=$'\033[0;31m'; GREEN=$'\033[0;32m'; YEL=$'\033[0;33m'; DIM=$'\033[2m'; NC=$'\033[0m'
PASS=0; FAIL=0; WARN=0

ok()   { printf "  %s✓%s %s\n" "$GREEN" "$NC" "$1"; PASS=$((PASS+1)); }
bad()  { printf "  %s✗%s %s\n     %s→ %s%s\n" "$RED" "$NC" "$1" "$YEL" "$2" "$NC"; FAIL=$((FAIL+1)); }
warn() { printf "  %s!%s %s\n" "$YEL" "$NC" "$1"; WARN=$((WARN+1)); }

# Services deliberately not expected to run here. fincept is listed because its
# upstream ships linux-x64 only and this is an arm64 machine, and because
# whether it stays a component at all is an open decision. Printed, never
# silent — a skip you cannot see is a skip you stop noticing.
SKIP="${HARMONY_HEALTHCHECK_SKIP:-fincept}"

printf "\nHarmony healthcheck\n"
printf "%s──────────────────────────────────────%s\n" "$DIM" "$NC"

if ! docker compose version >/dev/null 2>&1; then
  bad "docker compose unavailable" "install Docker Desktop, or start it"
  exit 1
fi

# ── 1. every service is up, and stayed up ────────────────────────────────────
printf "\nServices\n"
for svc in $(docker compose config --services); do
  if [[ " $SKIP " == *" $svc "* ]]; then
    warn "$svc skipped (HARMONY_HEALTHCHECK_SKIP)"
    continue
  fi

  # -aq, not -q: a stopped container is invisible to `ps -q`, and reporting
  # "no container" for one that exists but exited sends you to the wrong fix.
  cid=$(docker compose ps -aq "$svc" 2>/dev/null)
  if [[ -z "$cid" ]]; then
    bad "$svc was never created" "docker compose up --build -d $svc"
    continue
  fi

  status=$(docker inspect -f '{{.State.Status}}' "$cid" 2>/dev/null)
  restarts=$(docker inspect -f '{{.RestartCount}}' "$cid" 2>/dev/null)
  health=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{end}}' "$cid" 2>/dev/null)

  # `restarting` is the crashloop tell. Compose prints "Up Less than a second"
  # for it, which is why reading the status column is not enough.
  if [[ "$status" != "running" ]]; then
    bad "$svc is $status" "docker compose logs --tail=40 $svc"
    continue
  fi
  if [[ "${restarts:-0}" -gt 0 ]]; then
    bad "$svc has restarted ${restarts}x — crashlooping" "docker compose logs --tail=40 $svc"
    continue
  fi
  if [[ -n "$health" && "$health" != "healthy" ]]; then
    bad "$svc health is $health" "docker compose logs --tail=40 $svc"
    continue
  fi
  ok "$svc running${health:+ ($health)}"
done

# ── 2. is the running container the image the tag now points to? ─────────────
# `docker compose build` retags without touching a running container. The
# container keeps serving the old image id while the tag has moved on.
printf "\nContainer matches built image\n"
for svc in $(docker compose config --services); do
  [[ " $SKIP " == *" $svc "* ]] && continue
  cid=$(docker compose ps -q "$svc" 2>/dev/null) || continue
  [[ -z "$cid" ]] && continue

  running_img=$(docker inspect -f '{{.Image}}' "$cid" 2>/dev/null)
  tag=$(docker inspect -f '{{.Config.Image}}' "$cid" 2>/dev/null)
  tagged_img=$(docker image inspect -f '{{.Id}}' "$tag" 2>/dev/null)

  if [[ -z "$tagged_img" ]]; then
    warn "$svc: image $tag no longer exists locally"
  elif [[ "$running_img" != "$tagged_img" ]]; then
    bad "$svc is running a STALE image (${running_img:7:12} vs ${tagged_img:7:12})" \
        "docker compose up -d --force-recreate $svc"
  else
    ok "$svc on current $tag"
  fi
done

# ── 3. was that image built from this source? ────────────────────────────────
# Catches what the check above cannot: a build that FAILED, leaving both the tag
# and the container pointing at a good older image while the source has moved.
# Compares a content fingerprint baked in at build time (compose build.labels)
# against the same hash computed from the working tree. Content, not mtime — a
# fresh clone rewrites every mtime and would otherwise report the whole stack
# stale.
printf "\nImage was built from this source\n"
want=$(bash scripts/source-fingerprint.sh 2>/dev/null || echo "")
if [[ -z "$want" ]]; then
  warn "could not compute source fingerprint — skipping"
else
  for svc in $(docker compose config --services); do
    [[ " $SKIP " == *" $svc "* ]] && continue
    cid=$(docker compose ps -q "$svc" 2>/dev/null) || continue
    [[ -z "$cid" ]] && continue
    tag=$(docker inspect -f '{{.Config.Image}}' "$cid" 2>/dev/null)
    # Built images only; pulled ones (postgres, redis) have no source here.
    [[ "$tag" == harmony-* ]] || continue

    got=$(docker image inspect -f '{{index .Config.Labels "harmony.source"}}' "$tag" 2>/dev/null)
    if [[ -z "$got" || "$got" == "<no value>" || "$got" == "unknown" ]]; then
      warn "$svc: no source label — built before fingerprinting, or built without it (make up)"
    elif [[ "$got" != "$want" ]]; then
      bad "$svc was built from different source ($got, working tree is $want)" \
          "make up   — and check the build SUCCEEDED, a failed build leaves the old image"
    else
      ok "$svc built from this source"
    fi
  done
fi

# ── 4. the surfaces actually answer ──────────────────────────────────────────
printf "\nEndpoints\n"
if curl -sf --max-time 5 http://localhost:8000/healthz >/dev/null 2>&1; then
  ok "api /healthz"
else
  bad "api /healthz not answering" "docker compose logs --tail=40 api"
fi
if curl -sf --max-time 10 -o /dev/null http://localhost:3000 2>/dev/null; then
  ok "web responds on :3000"
else
  bad "web not answering on :3000" "docker compose logs --tail=40 web"
fi

# Registration is a first-run door on a single-operator system. If it is still
# open on something that can place trades, that is worth seeing every time.
if [[ "$(docker compose exec -T api printenv HARMONY_OPEN_REGISTRATION 2>/dev/null | tr -d '\r')" == "1" ]]; then
  warn "registration is OPEN (HARMONY_OPEN_REGISTRATION=1) — fine for a dev stack, never for a deployment"
else
  ok "registration closed to new accounts"
fi

# Migrations: a container can be healthy against a database a version behind.
head_rev=$(ls infra/migrations/versions/*.py 2>/dev/null | sed 's#.*/##' | cut -d_ -f1 | sort | tail -1)
db_rev=$(docker compose exec -T postgres psql -U harmony -d harmony -tAc \
  "SELECT version_num FROM alembic_version" 2>/dev/null | tr -d '[:space:]')
if [[ -z "$db_rev" ]]; then
  warn "could not read alembic_version"
elif [[ "$db_rev" == "$head_rev" ]]; then
  ok "migrations at $db_rev"
else
  bad "database at $db_rev, migrations go to $head_rev" "docker compose up -d api  (runs alembic on boot)"
fi

printf "%s──────────────────────────────────────%s\n" "$DIM" "$NC"
if (( FAIL > 0 )); then
  printf "%s%d failed%s, %d passed, %d skipped/warned\n\n" "$RED" "$FAIL" "$NC" "$PASS" "$WARN"
  exit 1
fi
printf "%s✓ %d passed%s, %d skipped/warned\n\n" "$GREEN" "$PASS" "$NC" "$WARN"
exit 0
