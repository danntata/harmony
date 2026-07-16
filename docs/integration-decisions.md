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
