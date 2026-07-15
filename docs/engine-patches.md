# Engine patches (pinned TradingAgents build)

Policy: docs/08 forbids casual monkey-patching of the framework. The patches
below are the deliberate exceptions the FX-A addendum budgets — each one is
narrow, idempotent, applied only when the real engine loads
(`harmony_engine.patches.apply_engine_patches()`), contract-tested against the
pinned version, and paired with an upstream intention.

## PATCH 1 — FX price precision

**Problem.** `tradingagents/dataflows/y_finance.py::get_YFin_data_online`
rounds all OHLC columns to 2 decimals ("for cleaner display"). On FX pairs
this destroys the data: EURUSD 1.08523 becomes 1.09 — a 47-pip error on every
bar, which poisons indicators, entries, stops, and the reflection loop.

**Patch.** Replace `get_YFin_data_online` (and `interface`'s direct import of
it) with a precision-aware equivalent: identical fetch, header, and CSV shape;
decimals chosen per instrument class (5dp FX majors, 3dp JPY crosses; metals
and equities keep upstream behavior via delegation to the original function).

**Blast radius.** FX/metal-classified symbols only; every other symbol routes
to the untouched original. If the fetch returns empty, we delegate to the
original so upstream's error handling (`NoMarketDataError`, staleness checks)
still owns failure semantics.

**Detection of drift.** `packages/engine/tests/test_real_contract.py` asserts
the patched function exists and that a patched call formats FX closes at 5dp.
An upstream rename breaks the contract test at version-bump time — revisit the
patch, don't paper over it.

**Upstream intention.** PR to make rounding precision-aware in upstream
(config knob `ohlc_decimals` or symbol-class detection). When merged and the
pin is bumped, delete PATCH 1 and its test.

## PATCH 2 — Spot gold/silver routing

**Problem.** Upstream maps `XAUUSD → GC=F` (COMEX gold futures). Futures
carry basis and roll effects and diverge from broker spot quotes — an
XAUUSD analysis priced off `GC=F` produces levels a broker account can't
reconcile.

**Patch.** Inside the same wrapped fetch: XAU/XAG pairs route to Twelve
Data's spot series (`TWELVEDATA_API_KEY`) formatted in the upstream CSV
shape. Without a key (or on any fetch error) we delegate to the original
futures path and prepend an explicit label — `# NOTE: spot feed
unavailable — priced from COMEX futures proxy…` — which flows into the
market report, satisfying the FX-A "explicit, labeled fallback" DoD.

**Verification.** Structural tests keyless; live spot-vs-broker-spread
check is `[!]` until a Twelve Data key exists.

## Considered and rejected

- **Re-rounding after fetch** — cannot restore destroyed precision.
- **Custom data vendor plugged via config** — the vendor abstraction covers
  fundamentals/news vendors, not this OHLC path, in the pinned version.
- **Forking the module** — a full copy drifts silently; the wrapper delegates
  to the original for everything except the FX branch.
