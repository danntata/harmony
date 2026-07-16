# Live-trading readiness memo

Status: **input to legal review — no live execution work may be scheduled
before that review happens.** This release ships paper/demo execution only;
the constraint is structural (practice host pinned in `harmony_core.execution`,
grep- and test-asserted in CI), not a feature flag.

## Why live execution is a legal question first

Routing real retail orders implicates, per jurisdiction:

1. **Licensing / registration.** Transmitting orders for others is typically a
   regulated activity (e.g. broker-dealer registration under SEC/FINRA rules
   in the US; MiFID II investment-services authorization in the EU; FCA
   permissions in the UK). "We only forward to the user's broker" does not
   automatically exempt a platform that decides *what* and *when*.
2. **Investment-advice boundaries.** AI-generated signals with one-tap
   execution look like personalized recommendations. That triggers
   suitability/appropriateness obligations (Reg BI in the US, MiFID II
   appropriateness tests in the EU) that pure research products avoid.
   White-label tenants make this harder: *their* regulatory status governs
   what the platform may enable per tenant.
3. **Automated/algorithmic trading rules.** Scheduled auto-execution of real
   money adds algo-trading governance (MiFID II RTS 6-style controls, kill
   switches, testing evidence) and market-abuse monitoring duties.
4. **Cross-border reach.** A multi-tenant SaaS cannot rely on one home
   jurisdiction; tenant-level geo-fencing and per-jurisdiction feature gates
   are prerequisites.

## The architecture we would review (bring-your-own-broker)

- The user owns the brokerage relationship and credentials; Harmony holds a
  **user-committed mandate** (instrument whitelist, size/exposure/leverage
  caps, daily limits, expiry, kill switch) mirroring the paper mandate
  system already shipped — same fail-closed gate, different adapter.
- Harmony never takes custody of funds; no transfer/withdraw/deposit
  endpoints exist (CI-asserted) and none would be added.
- Every order remains traceable: user → signal → debate transcript →
  mandate version → broker transaction (the audit chain shipped in VT-B).
- Per-tenant enablement only after the tenant demonstrates its own
  authorization to offer execution to its users.

## Suitability, disclosure, insurance

- Mandatory risk disclosures per instrument class (leverage warnings already
  shipped); suitability questionnaire before any live mandate commit.
- Backtest/paper results carry "hypothetical performance" disclaimers
  (shipped); live marketing material would need compliance review.
- E&O / technology-errors insurance review before any live order path.

## Required before scheduling any live work

1. Jurisdiction matrix from counsel (US, UK, EU, UAE at minimum).
2. Decision: platform registers vs. partners with a licensed introducing
   broker vs. tenant-carries-license model.
3. Compliance runbook: complaint handling, best-execution reporting,
   record-keeping retention windows.
4. Sign-off from Dan on the chosen model + budget for compliance tooling.

**Until every item above is closed, the only executable account is a demo
account.** The CI gate (`test_no_live_code_paths`, `test_execution_unit.py`)
fails the build if a live-broker host or live-mode config path appears.
