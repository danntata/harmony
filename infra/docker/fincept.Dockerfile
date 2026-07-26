# FinceptTerminal streamed over KasmVNC (FIN-A).
#
# Verify-then-build findings (docs/integration-decisions.md): the release
# .deb links against SYSTEM Qt >= 6.8 (bookworm ships 6.4 — fails with
# missing libQt6Charts), but the `-setup.run` asset is a type-2 AppImage
# bundling the full Qt 6.8 runtime (31 libQt6* libs + xcb plugin, verified
# by extraction). We extract it once at build time (no FUSE needed) and run
# its AppRun under KasmVNC. Upgrades are deliberate: bump the ARGs, replay
# the docs/fincept-setup.md smoke checklist.
FROM debian:bookworm-slim AS extract

ARG FINCEPT_VERSION=4.2.0
ARG FINCEPT_SHA256=5209d8318c2bbce6edb72296da631c0b0fff09690edb482bfb6ddf8cfe0a37ed

RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates && \
    curl -fL --retry 6 --retry-all-errors --retry-delay 3 -C - \
        -o /tmp/fincept.run \
        "https://github.com/Fincept-Corporation/FinceptTerminal/releases/download/v${FINCEPT_VERSION}/FinceptTerminal-${FINCEPT_VERSION}-linux-x64-setup.run" && \
    echo "${FINCEPT_SHA256}  /tmp/fincept.run" | sha256sum -c - && \
    chmod +x /tmp/fincept.run && \
    cd /opt && /tmp/fincept.run --appimage-extract > /dev/null && \
    mv squashfs-root fincept && rm /tmp/fincept.run


FROM lscr.io/linuxserver/baseimage-kasmvnc:debianbookworm

# Font trap (task DoD): Qt6 under headless Xvfb renders block glyphs without
# real fonts — dejavu + liberation + fc-cache are mandatory, not cosmetic.
# The X/GL client libs cover what the AppImage expects from the host.
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        fonts-dejavu fonts-liberation \
        libgl1 libegl1 libopengl0 libxcb-cursor0 libxkbcommon0 \
        libxkbcommon-x11-0 libfontconfig1 libfreetype6 libdbus-1-3 \
        libnss3 libasound2 && \
    fc-cache -f && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

COPY --from=extract /opt/fincept /opt/fincept

# No GPU in the Colima VM: software GL, XCB platform (their own runtime env).
ENV QT_QPA_PLATFORM=xcb \
    LIBGL_ALWAYS_SOFTWARE=1 \
    TITLE="Fincept Terminal"

# KasmVNC launches whatever /defaults/autostart execs under its Xvfb session.
COPY infra/docker/fincept-autostart /defaults/autostart
RUN chmod +x /defaults/autostart /opt/fincept/AppRun

# Base-image template bug under SUBFOLDER: the websockify location forwards
# the FULL /<subfolder>/websockify path to the VNC server, which only serves
# /websockify → 404 and the stream never connects. Adding a URI to proxy_pass
# makes nginx replace the matched prefix. (The conf regenerates from this
# template on every container start.)
# (verified in-container: Xvnc serves the socket at /websockify and requires
# an Origin header on the handshake — Harmony's bridge sends one)
RUN sed -Ei 's|(proxy_pass\s+http://127\.0\.0\.1:6901);|\1/websockify;|' \
    /defaults/default.conf

# Stale X lock trap (debugged 2026-07-26). If Xvnc dies uncleanly it leaves
# /tmp/.X1-lock behind. s6 restarts the service, Xvnc finds the lock, prints
# "Server is already active for display 1" and dies again — forever. The
# container stays "Up" while the display never comes back, so the KasmVNC
# client has no framebuffer and the browser throws
# "TypeError: cannot read properties of undefined".
#
# init-custom-files only runs at cold start, which does not help a mid-life
# restart loop, so the cleanup belongs in the service's own run script where
# it executes on EVERY attempt. This container runs exactly one X server, so
# clearing all locks is safe.
RUN sed -i '/^exec s6-setuidgid abc/i rm -f /tmp/.X*-lock /tmp/.X11-unix/X* 2>/dev/null || true' \
    /etc/s6-overlay/s6-rc.d/svc-kasmvnc/run

# Fincept state (PIN, settings, connector keys) lives under the kasm user's
# home inside /config — the named volume in compose persists it.
VOLUME /config

EXPOSE 3000
