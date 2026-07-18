# Cost audit (release gate) — measured 2026-07-17

## What can be measured today

The stack has run **940+ analyses** and a full validation/execution pipeline
in Docker, keyless (`ENGINE_MODE=stub`). Infra-side costs are real and
measured; **LLM costs are [!] credits-gated** — the model below fills in the
moment one real run happens.

### Pipeline latency (measured, stub engine, 8 GB Colima VM)

| asset class | timeframe | runs | avg s | p95 s |
|---|---|---|---|---|
| equity | 1d | 855 | 11.7 | 13.0 |
| fx | 4h | 56 | 7.6 | 8.1 |
| metal | 1d | 26 | 8.4 | 8.7 |
| metal | 4h | 3 | 7.5 | 7.7 |

Interpretation: pipeline overhead (queue → engine → report → signal →
validation enqueue → SSE) is **~8–13 s end-to-end** before any LLM time.
Real runs add LLM latency on top (minutes, dominated by debate rounds).

### Validation (VT sidecar)

- Credit-less attempts terminate in ≤ ~95 s (pre-flight fail-fast at <1 s
  when the sidecar reports no LLM key; 90 s start-grace as backstop).
- One full metric-producing shape observed (cache-primed): ~10 min ceiling
  budgeted (queue timeout 45 min covers full-zoo benches).
- Cache: identical setup geometry inside one candle period = zero marginal
  cost (redis vtcache, TTL = candle period).

### Alpha Zoo benches (keyless — factor math + public data)

- academic × sp500 (10 factors): ~3–4 min, dominated by the Yahoo download;
  warm-panel repeat ~20 s.
- Estimator shipped in-product: `2 + 0.08 × factors × universe_weight` min.
- Quota: 5/tenant/day (env), 429 past it.

## Real LLM cost model ([!] fill with first funded runs)

Per analysis ≈
`(4 analysts × quick_think) + (2×rounds × debate) + trader + risk + PM`.
With the default pair (deep=claude-fable-5, quick=claude-haiku-4-5) and
2 debate rounds, budget rows land here after one funded run each:

| item | est. tokens (in/out) | measured $ |
|---|---|---|
| equity 1d analysis | — | ⏳ |
| fx 4h analysis | — | ⏳ |
| VT validation (agentic backtest) | — | ⏳ |
| VT shadow deep-dive | — | ⏳ |

Per-tenant guardrails already enforced pre-spend: analyses/user/day,
concurrent-analyses cap, validations/day, benches/day; cadence cost
confirmation on watchlist auto-analyze (runs/day × est $/run surfaced
before enabling).

## Tier-pricing feed

Until the ⏳ rows land, tier pricing can be bounded: infra cost per analysis
is cents (seconds of CPU); the LLM line dominates and scales linearly with
debate rounds — tiers should gate `max_debate_rounds` and daily quotas
(already implemented) rather than raw seat count.
