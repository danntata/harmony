# Fincept ↔ Harmony MCP wiring & operator recipes (FIN-B)

Status: server side complete and test-proven; the Fincept-side wiring and
recipe screenshots land during the operator's provisioning pass (they need a
signed-in Fincept with its node editor).

## The Operator API

- Endpoint (compose network only): `http://operator-api:9100/mcp`
  (MCP streamable HTTP). Auth: `Authorization: Bearer $OPERATOR_TOKEN`.
- Tool surface (12 tools, read + judge — **no execution tool exists; a
  release-gate test asserts the surface stays clean**):
  - reads: `list_signals` (incl. `status=contested`), `get_signal_thread`,
    `explain_signal`, `compare_signals`, `get_signal_provenance`,
    `get_report`, `get_demo_positions`, `get_performance`
  - async: `trigger_analysis(symbol, timeframe)` → `{task_id}` ack in <2 s;
    poll `list_signals` / `get_signal_thread`
  - judgment: `set_signal_status(id, approve|reject|needs_review|escalate|archive)`
    (reject ⇒ automation-ineligible), `attach_operator_note(id, text)` —
    both versioned, surfaced on the web signal card + audit thread
- Design: `apps/operator-api` keeps transport (server.py) separate from
  domain logic (domain.py) so REST/WS facades can join the same service
  later without a second app.

## Registering in Fincept (operator pass)

1. Terminal tab → Fincept's node editor → MCP tool configuration.
2. Add server: URL `http://operator-api:9100/mcp`, header
   `Authorization: Bearer <OPERATOR_TOKEN from .env>`.
3. Optionally add `vibe-trading-mcp` (`vibetrading` container) the same way.
4. Config persists on the `fincept_state` volume.

## Command-deck recipes (execute once + screenshot during the pass ⏳)

1. **Contested-signal deep-dive** — `list_signals(status="contested")` →
   `get_signal_thread` + `get_signal_provenance` into a node graph →
   cross-examine with Fincept's QuantLib/agent modules →
   `set_signal_status(approve|reject)` + `attach_operator_note` with the
   reasoning. The judgment appears on Harmony's signal card instantly.
2. **Pre-event prep** — before a red-folder release: `list_signals(status=
   "active")` for watchlist state, `trigger_analysis` on the pairs that
   matter (async — ack now, read the thread after the run), run Fincept's
   macro agents alongside; annotate stance with `attach_operator_note`.
3. **Weekly review** — `get_performance()` per cohort vs Fincept's own
   portfolio analytics; `compare_signals(symbol)` on core pairs to see
   conviction evolution; archive stale signals with `set_signal_status`.
