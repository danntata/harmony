#!/usr/bin/env bash
# A content hash of everything a built image depends on.
#
# Deliberately content-based, not mtime-based. A restore, a `git checkout` or a
# fresh clone rewrites every mtime without changing a byte, so a timestamp
# comparison reports the whole stack stale on a machine that just cloned it —
# noise that teaches you to ignore the check.
#
# Deliberately repo-wide rather than per-service. A per-service file list would
# be more precise and would drift the first time a shared module moved; this
# errs toward "rebuild", which layer caching makes cheap, and never toward
# falsely reporting an image fresh.
set -euo pipefail
cd "$(dirname "$0")/.."
git ls-files apps packages infra/docker compose.yaml \
  | tr '\n' '\0' \
  | xargs -0 shasum -a 256 2>/dev/null \
  | shasum -a 256 \
  | cut -c1-16
