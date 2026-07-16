# FX demo execution — decision record (VT-B task 1)

Date: 2026-07-16 · Status: **decided** · Owner: engineering

## The question

Harmony's primary market is FX/metals, but Vibe-Trading's connector layer has
no FX broker. How do EURUSD/XAUUSD demo orders execute in this release?

## What the spike found (verified in the pinned `vibe-trading-ai==0.1.11`)

1. **No OANDA (or any FX) connector upstream.** The live registry
   (`src/live/registry.py`) curates exactly: robinhood, ibkr, tiger,
   longbridge, alpaca, okx, binance, futu, dhan, shoonya, trading212.
2. **VT connectors are MCP servers wrapped by an order guard** (mandate gate +
   kill switch, default-deny classification: UNKNOWN tools are treated as
   WRITE and never exposed ungated). Solid design — but it means a new
   connector is a full MCP server + curated classification map + paper/live
   structural guard, landed through upstream review.
3. **VT execution is agent-mediated end to end.** `POST /mandate/commit`
   requires a `proposal_id` produced *by the agent in a session*; order tools
   are called by the agent. Without an LLM key in the sidecar, nothing
   executes. Our validations are already credits-gated by this; putting
   execution behind the same gate would couple "place a paper order" to LLM
   spend and availability. For a deterministic two-tap execute flow, that is
   the wrong dependency.

## Options considered

| Option | Verdict |
| --- | --- |
| (a) Contribute an OANDA practice connector upstream to VT | **Right long-term, cannot ship this release.** Full MCP connector + review cycle on their timeline; and even merged, execution stays agent-mediated + credits-gated. Queued as a post-release contribution. |
| (b) MT5 demo bridge via VT's MQL5 export | Semi-automatic (human carries the file), Windows/MT5 runtime outside our Docker-first constraint. Rejected. |
| (c) **Native OANDA v20 practice adapter inside Harmony** | **Chosen.** OANDA's v20 REST API is stable, token-authed, and has a hard host split between practice (`api-fxpractice.oanda.com`) and live (`api-fxtrade.oanda.com`). A thin adapter with the practice host **pinned as a structural constant** cannot reach live money by construction. Deterministic, no LLM in the loop, fully testable in compose via a stub broker. |

## The decision

- Harmony ships its own execution layer: `harmony_core.execution` with a
  `Broker` interface and two implementations —
  `StubBroker` (deterministic fills for CI/dev, same seed discipline as the
  engine stub) and `OandaPracticeBroker` (v20 REST, **base URL is a module
  constant pointing at the practice host; there is no code path that accepts
  a live host or a live account type — configs that try are rejected at the
  adapter with a test asserting it**).
- Mandates (paper-only: instrument whitelist, max units/order, max exposure,
  max trades/day, kill switch) live in Harmony's DB and are enforced
  server-side before any broker call — mirroring VT's fail-closed gate design,
  which we adopt as the reference semantics.
- Equities/crypto paper later reuse the same `Broker` interface (Alpaca paper /
  exchange testnets); VT's connectors remain an option for those once
  execution-by-agent is acceptable.
- Upstream OANDA contribution to Vibe-Trading is queued post-release
  (tracked in TASKS backlog).

## Blockers noted

- `[!]` Real practice-account round-trip needs an OANDA practice account +
  API token from Dan (free signup). Until then the stub broker proves the
  full flow; the OANDA client is contract-tested against recorded shapes.

**Hard gate unchanged:** no live-money order execution ships anywhere in this
release. The adapter's practice-host pinning is itself test-asserted.
