# Fincept free-tier capability matrix (PS-B)

**Purpose:** classify every Fincept Terminal feature as **local-free** (usable
with no credits), **metered** (consumes Fincept Quant Library credits), or
**paid-only**, so no Harmony operator workflow ever depends on a paid Fincept
module. This is the input to `docs/dedupe-decisions.md`.

## Authoritative source: the live pricing page (2026-07, account on Free Trial)

The pricing page meters **exactly one thing — the hosted Fincept Quant Library
API** — by credits. Everything else in the terminal is *not on the metered
list*. Verbatim from the plans:

| Plan | Price | Credits | Rate limit | Concurrency | Quant Library modules unlocked |
|---|---|---|---|---|---|
| **Free Trial (ACTIVE)** | $0 | 350 | 10 req/min | none | **Core, Scheduling** (0 credits/request) |
| Basic | $10/mo | 1,000 | 30 req/min | none | Statistics, Numerical, Solver, Economics (1 cr) |
| Standard | $25/mo | 3,000 | 30 req/min | 2 | Analysis, Curves, Pricing, Instruments, Stochastic, Volatility (2 cr) |
| Professional | $50/mo | 7,500 | 30 req/min | 3 | Models, Portfolio, Risk, Regulatory, ML, Physics (5 cr) |
| Enterprise | $100/mo | 16,000 | 30 req/min | 5 | all of the above |

**The credit meter is the Quant Library API only.** The pricing page says
nothing about metering data browsing, charts, news, the node editor / MCP, or
the AI agents — those run inside the terminal against the user's *own*
data-connector keys and *own* (bring-your-own) LLM keys.

## Capability classification

Legend: 🟢 local-free · 🟡 metered (Quant Library) · 🔴 paid-only ·
⏳ *empirical confirmation pending the operator's Fincept sign-in* (the terminal
is currently gated at Fincept's email-verification screen — see note below).

| Feature area | Class | Basis |
|---|---|---|
| **Data browsing / market data screens** | 🟢 ⏳ | not on the metered list; uses the operator's own data-connector keys |
| **Charts** | 🟢 ⏳ | rendering is client-side; not metered |
| **News feeds** | 🟢 ⏳ | not metered; connector/scrape-based |
| **Node editor + MCP client** | 🟢 ⏳ | the integration surface Harmony's Operator API plugs into; not metered |
| **AI agents (bring-your-own LLM key)** | 🟢 ⏳ | the *agent* runs on the operator's LLM key; not a Quant Library call |
| **Quant Library — Core, Scheduling** | 🟢 | Free Trial: 0 credits/request (350-credit / 10-req-min envelope) |
| **Quant Library — Statistics / Numerical / Solver / Economics** | 🟡 | Basic ($10), 1 credit/call |
| **Quant Library — Analysis / Curves / Pricing / Instruments / Stochastic / Volatility** | 🟡 | Standard ($25), 2 credits/call |
| **Quant Library — Models / Portfolio / Risk / Regulatory / ML / Physics** | 🟡🔴 | Professional/Enterprise ($50+), 5 credits/call |

## The inversion rule (why this matters for dedupe)

Harmony's **house quant is the Vibe-Trading sidecar** — validation, backtests,
and the 460-factor Alpha Zoo — which is **local, unlimited, zero marginal
cost**. Fincept's Quant Library (Statistics → Portfolio → Risk → ML) is the
**metered** equivalent. Therefore:

- **Harmony never defers quant work to Fincept's paid Quant Library.** The Lab
  / Alpha Library stays Harmony-native (VT-backed), *not* retired to Fincept.
- **Operator recipes use only Fincept's 🟢 surface** — data browsing, charts,
  news, the node editor/MCP, and BYO-key agents. The three FIN-B recipes
  (contested-signal deep-dive, pre-event prep, weekly review) are re-checked
  against this table in the release gate; none may touch a 🟡/🔴 module.

## Rate-limit behavior

Free Trial: **10 requests/min, no concurrency** — but this throttle applies to
the **Quant Library API**, which Harmony does not call. Harmony's own data
path (Alpha Vantage / Twelve Data) has its own independent limits, handled by
the PS-A vendor budget guard. The two do not interact.

## Empirical-confirmation note (⏳)

The rows marked ⏳ are classified from the pricing page (which lists *only*
Quant Library metering) — a strong signal, but the addendum asks for empirical
confirmation. The running terminal is currently gated at Fincept's **email
verification** screen (account auth — the operator's step, not automatable).
During the operator's one-time Fincept sign-in, walk data browsing → a chart →
news → the node editor and confirm each renders with **no credit deduction**
(the 350-credit balance stays put); check off the ⏳ rows and screenshot.
Nothing in the dedupe table below depends on an ⏳ row being *metered* — they
are all presumptively free — so the table can be decided now and the ⏳
confirmation is a formality.
