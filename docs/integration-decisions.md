# Integration decisions

## FinceptTerminal (operator command deck) — deployment posture

Recorded 2026-07-16, per the Fincept addendum.

- Harmony is a personal, single-operator deployment. Under Fincept's dual
  license, personal individual use falls under the free AGPL-3.0 tier, so
  FinceptTerminal ships as part of this stack (containerized, KasmVNC-streamed).
- Fincept is **not a pipeline stage**: the automated spine remains
  TradingAgents → Vibe-Trading (analysis → validation → conviction → demo
  execution → notifications) and runs to completion whether or not Fincept is
  up. Fincept is a parallel operator surface that reads and acts through the
  Operator API (MCP); it can trigger analyses, set signal statuses, and attach
  notes — it can never place an order (hard guardrail, test-asserted).
- No programmatic Fincept API exists today (roadmapped Q3 2026) — hence the
  streamed-GUI approach rather than integration.
- Toolchain pins, image findings, and the KasmVNC verification land here when
  FIN-A starts (verify-then-build task).

### FIN-A verify-then-build findings (2026-07-17)

Verified against the live repo, its Dockerfile (raw), and the GitHub releases
API — not from summaries:

- **What Fincept is now:** a native **C++20 / Qt 6.8.3** desktop app with
  embedded Python 3.11.9 analytics ("50+ screens"); the repo is 53% C++.
  Earlier plans assumed a Python/DearPyGui app — obsolete.
- **Release state:** latest is **v4.2.0 (2026-07-07)**. Prebuilt Linux
  artifacts exist: `FinceptTerminal-4.2.0-linux-x64.deb` (55.4 MB, targets
  Debian 11+/Ubuntu 20.04+), plus .run/.rpm/.bin variants.
- **Their Dockerfile is CI-only as advertised:** debian:trixie multi-stage
  SOURCE build (Qt 6.8.3 via aqtinstall, CMake 3.27.7, g++-13, full XCB
  stack), `QT_QPA_PLATFORM=xcb`, expects a host X11 socket. Building Qt +
  the app from source inside our image would cost 30–60+ min builds and
  multi-GB layers on the 8 GB Colima VM.
- **Image decision:** install the **pinned v4.2.0 .deb** into
  `lscr.io/linuxserver/baseimage-kasmvnc:debianbookworm` (bookworm = Debian
  12 ≥ their Debian 11 floor; KasmVNC provides Xvfb + WebSocket streaming +
  web client out of the box). Source build stays the documented fallback if
  the .deb's runtime deps clash with bookworm.
- **Pins to respect:** app version pinned by exact release asset URL +
  sha256; `QT_QPA_PLATFORM=xcb`, `LIBGL_ALWAYS_SOFTWARE=1` (no GPU in the
  VM); `fonts-dejavu` + `fonts-liberation` + `fc-cache -f` baked in (Qt6
  block-glyph trap); KasmVNC max FPS capped per the idle-CPU task.
- **License posture unchanged:** dual AGPL-3.0/commercial; personal
  single-operator deployment = AGPL tier (see above). The .deb is consumed
  unmodified from the official release — no source modification, no
  distribution.
