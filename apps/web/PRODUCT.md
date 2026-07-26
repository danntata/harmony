# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

**Primary — the principal.** The operator of a small AI-driven trading desk (in the mockup's fiction, "Mr. Delacroix"). They launch analyses, watch multi-agent reasoning stream in, read the quant desk's independent verdict, and decide what gets staged. Sessions are long, at a desk, in low ambient light, with the screen dense and read continuously rather than glanced at. They act on figures, so figures must be unambiguous.

**Secondary — the tenant admin.** Configures external API keys, LLM providers, feature flags, branding, notification templates and the operator token. Often the same person as the principal in single-operator deployments.

**Tertiary — white-label client firms.** Each runs an isolated tenant with its own brand name and theme tokens; tenancy is enforced in the database (Postgres RLS), not in the UI.

## Product Purpose

Harmony Capital is a white-label, multi-tenant AI hedge-fund SaaS. It wraps three engines behind one pipeline:

- **TradingAgents** — a multi-agent LLM analysis engine (analyst lenses, bull/bear debate, trader proposal, risk assessment, final decision).
- **Vibe-Trading** — an independent quant sidecar that empirically backtests the exact setup a decision produced, returning win-rate, expectancy, max drawdown, Monte-Carlo confidence and an equity curve.
- **Fincept Terminal** — the operator deck where human judgment is applied.

The pipeline is: **analysis → validation → conviction gate → operator judgment → demo execution → outcome.** Success is the principal understanding *why* a recommendation exists and being able to accept or reject it with evidence in front of them.

## Positioning

The mechanism a neighbouring product could not truthfully copy: every conviction verdict is paired with an **independent empirical backtest of that same setup**, and the two are combined into a reproducible composite conviction score whose components are stored so the score survives formula changes. When the LLM's confidence and the empirical result disagree beyond a threshold, the signal is marked **contested** and held at a gate for a human — it does not quietly proceed.

This is not signals-as-a-service. It is a research desk you watch work.

## Operating Context

- Docker Compose on a single VPS (Colima locally); Next.js web, FastAPI API, arq worker, Postgres 16, Redis, plus the VT and Fincept sidecars.
- Live analysis is streamed over SSE with Postgres-backed replay, so a reconnect never loses the reasoning trail.
- Tenancy is data, not code: RLS policies on every tenant table.
- Instruments span **equity, index, FX, metal, crypto**; timeframes are **15m, 1h, 4h, 1d**, anchored to the last closed candle — never a forming bar.
- Operator judgment is applied through the Fincept MCP deck (`explain_signal`, `set_signal_status`, `attach_operator_note`), not through a web form.
- External market data is rate-limited on free tiers and degrades to a labelled stub rather than failing.

## Capabilities and Constraints

**Confirmed capabilities.** Analyses with live streaming; persisted reports; signal derivation; VT validation and composite conviction; operator judgment axis (approve / reject / needs_review / escalate / archive); demo (paper) orders and positions; notifications across in-app, push and email; a shared server-side filter grammar with saved presets and preset alerts; the Signal Journey; strategy ingestion and scans; backtests; an encrypted integrations registry with hot reload; runtime feature flags.

**Hard constraints.**
- **No live-money execution anywhere.** Demo/paper only; the absence of order-routing surfaces is test-asserted. This is not a setting to be flipped.
- The product produces research and analysis and is **not investment advice**; a disclaimer is required on analysis-bearing surfaces, and the legal page carries the full text.
- Content Security Policy is `font-src 'self' data:` and `default-src 'self'` — **no external font, script, or style origin may be introduced.** Fonts must be self-hosted at build time.
- `frame-ancestors 'self'` — same-origin framing only.
- Secrets are AES-GCM encrypted at rest; the database is the source of truth and Redis carries ciphertext for hot reload.

**Open / in progress.** Multi-turn strategy conversation persistence is being added now; it does not yet exist.

## Brand Commitments

- **Name:** Harmony Capital. White-label: a tenant's `brand_name`, logos and `theme_tokens` override the default at runtime, resolved before first paint.
- **Design system: "Harmony OS", pinned by the user** from `docs/mockups/A-billionaire-yacht`. This is a binding brief, not a reference — its tokens, component vocabulary and restraint principles are canonical.
- **Dark-only identity**, confirmed 2026-07-26: a deep glossy-black canvas. The light "vellum" theme is withdrawn from the UI, but its token architecture is preserved so it remains re-addable from variables alone.
- **Typefaces:** Inter (interface), Cormorant Garamond (the one ceremonial figure per surface), JetBrains Mono (every figure, timestamp and identifier). Self-hosted.
- **Voice:** plain, specific, unhyped. Controls name their action; errors name the problem and the recovery. Money is described, never sold.

## Evidence on Hand

- **The pinned mockup** — `docs/mockups/A-billionaire-yacht/`: 7 built pages, `assets/harmony.css` (374 classes), `assets/harmony.js`, and 7 authored documents including `DESIGN-SYSTEM.md`, `COMPONENT-INVENTORY.md` and `ACCESSIBILITY.md`.
- **A working backend** — `apps/api`, `apps/worker`, `packages/core`, `packages/engine`, `apps/operator-api`, with a green test suite (134 core/engine plus integration flows).
- **Project documents** — `docs/fincept-free-tier.md`, `docs/dedupe-decisions.md`, `docs/nav-route-map.md`, `docs/qa-matrix.md`, `docs/integrations.md`.

**Absences that must never be fabricated.** There are **no production users, no track record, no assets under management, no customers, no testimonials, no pricing and no performance history.** Phase 13 (production deployment) has not happened. Any figure shown in the product must come from the running system; no synthetic number may appear on a trading surface.

## Product Principles

1. **Money is shown, not shouted.** The figure a principal acts on gets the ceremonial face and tabular figures. Colour carries direction, never volume.
2. **The irreversible asks twice.** Anything that stages an order shows an exposure diff, requires explicit confirmation, and leaves an undo window. Contested signals are held for a human.
3. **Real data or a designed empty state.** A sparse honest screen beats a dense invented one. Empty and degraded states are first-class design work.
4. **One pipeline, one way to watch it move.** Scans, manual launches and scheduled runs all surface in the same Journey; there are never two disjoint workflow views.
5. **Layered change.** Capabilities are retired behind runtime flags, not deleted, so any retirement is reversible without a deploy.

## Accessibility & Inclusion

- Body and placeholder text ≥ 4.5:1; large text ≥ 3:1. Gold is permitted on type only via `--accent-text`; `--accent` is reserved for non-text fills where 3:1 applies.
- **State is never signalled by hue alone** — selected, active, contested and categorical states also carry a shape, weight, icon or text label.
- `prefers-reduced-motion: reduce` collapses durations, freezes live pulses and completes chart draw-on instantly.
- Keyboard: a skip link is the first tab stop; the off-canvas rail and confirmation sheets trap focus; the command palette restores focus on close; tables maintain `aria-sort`.
- Figures use tabular numerals so digits do not reflow as prices tick.
