# Fincept Terminal — first-run provisioning & upgrade runbook (FIN-A)

Status: DRAFT — steps below are the designed flow; items marked ⏳ get
confirmed/annotated during the first real provisioning pass.

## What runs where

- `fincept` compose service: FinceptTerminal **v4.2.0** (pinned .deb,
  sha256-verified in `infra/docker/fincept.Dockerfile`) on
  `linuxserver/baseimage-kasmvnc:debianbookworm`. No published ports.
- The stream is reachable ONLY via Harmony: **Terminal tab** (admin-only) →
  `GET /v1/terminal/session?access_token=…` → HttpOnly cookie scoped to
  `/v1/terminal` → proxied KasmVNC web client + WebSocket.
- State (PIN, settings, connector keys, MCP config) persists in the
  `fincept_state` volume mounted at `/config`.

## First-run provisioning (one-time, through the stream)

1. `docker compose up -d fincept` and wait for healthy (first boot builds
   the X session; allow ~30–60 s).
2. Sign in to Harmony as an admin → **Terminal** tab.
3. Complete Fincept's own first-run flow in the streamed UI: ⏳
   - PIN / local auth setup
   - data-connector keys (entered inside Fincept, stored on the volume —
     never in Harmony's DB)
   - theme/layout preferences
4. Restart check: `docker compose restart fincept`, reload the tab — PIN and
   settings must survive (volume persistence DoD).

## Gotchas actually encountered

- **The release .deb does NOT bundle Qt.** It links against system Qt ≥ 6.8;
  bookworm ships 6.4 → `libQt6Charts.so.6: cannot open shared object file`
  crash-loop. The `-setup.run` asset is a type-2 **AppImage** that bundles
  the full Qt 6.8 runtime (31 libQt6\* libs + the xcb platform plugin) — the
  image extracts it at build time (`--appimage-extract`, no FUSE needed) and
  autostarts `/opt/fincept/AppRun`. This is why the Dockerfile pins the .run,
  not the .deb.
- **Stale autostart on the volume:** the KasmVNC base copies
  `/defaults/autostart` into `/config/.config/openbox/autostart` ONLY on
  first boot. If the launch command ever changes in the image, either delete
  that file on the volume or reset the `fincept_state` volume — otherwise the
  container keeps exec'ing the old path ("not found" in logs).
- **Iframe cookies:** the stream iframe is cross-site in dev (web :3000
  embedding api :8000) — the terminal session cookie must be
  `SameSite=None; Secure` (Lax cookies are silently omitted in cross-site
  iframes → blank frame with 401s). localhost is a trustworthy origin, so
  Secure works over dev http. The API's global `X-Frame-Options: DENY` is
  overridden on `/v1/terminal/*` with `CSP frame-ancestors` for the web
  origin.
- **Fonts:** Qt6 under headless Xvfb falls back to block glyphs without real
  fonts. The image bakes `fonts-dejavu` + `fonts-liberation` + `fc-cache -f`.
  If glyphs ever break after an upgrade, check this first.
- **Software GL:** no GPU in the VM — `LIBGL_ALWAYS_SOFTWARE=1` and
  `QT_QPA_PLATFORM=xcb` are set at the image level.
- **The VNC data socket needs two fixes (both baked in):** Xvnc serves its
  websocket at `/websockify` on port 6901 and **rejects Origin-less
  handshakes** — the API bridge sends `Origin` explicitly; and the base
  image's SUBFOLDER nginx template forwards the full subfolder path to Xvnc
  (404) — the Dockerfile rewrites `proxy_pass` with a `/websockify` URI so
  nginx strips the prefix.
- **No bridge keepalive:** Xvnc never answers WebSocket protocol pings; the
  `websockets` client's default keepalive killed the stream with 1011 after
  ~40 s. The bridge connects with `ping_interval=None` — liveness belongs to
  the endpoints, the bridge stays passive.
- **Idle CPU:** the stream encodes damage maps continuously;
  `FINCEPT_MAX_FPS` (default 20) caps steady-state cost. Raise per session
  in the KasmVNC side panel if smoother interaction is wanted.
  **Measured** (Colima 8 GB VM, no viewer attached, cap=20): **0.40 % CPU,
  140 MB RSS** — comfortably cold at idle.
- **First-run state:** SKIP defers Fincept's library download; the setup
  screen returns until BEGIN SETUP completes (3–5 min, writes its Python
  runtime + workspaces to `/config`, survives restarts). Completing setup
  and signing in to a Fincept account is the operator's one-time pass —
  Harmony never sees those credentials.
- **Dev-browser caveat:** the in-app preview browser used for CI-style
  checks blocks cross-site iframe navigations, so the Terminal tab shows an
  empty frame THERE while the same proxied URL renders fully top-level. A
  normal Chrome/Firefox/Safari with both origins reachable embeds fine
  (CSP frame-ancestors is set for the web origin).

## Upgrade runbook (mirrors the vibe-trading pin policy)

1. Read the new release notes; note any .deb dependency changes.
2. Compute the new asset's sha256:
   `curl -fL <release .deb url> | shasum -a 256`.
3. Bump `FINCEPT_VERSION` + `FINCEPT_SHA256` ARGs in
   `infra/docker/fincept.Dockerfile`.
4. `docker compose build fincept && docker compose up -d fincept`.
5. Smoke checklist: Terminal tab loads in <3 s on LAN → fonts render (no
   block glyphs) → interactive input works → PIN/settings survived →
   `GET /v1/admin/services` shows fincept healthy.
6. Commit the pin bump as its own `fin-a: bump fincept to vX.Y.Z` commit.
