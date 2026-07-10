# 4. Frontend Route Map & Component Hierarchy

Next.js 15 App Router. Route groups: `(marketing)` public, `(auth)` Clerk pages, `(app)` product shell, `(admin)` admin panel. Theme = CSS variables injected in root layout from `tenant_branding.theme_tokens` (server-fetched by domain/slug) — the white-label mechanism.

## 4.1 Route map

```
app/
├─ (marketing)/                      # public, tenant-branded
│  ├─ page.tsx                       # landing
│  └─ pricing/page.tsx               # tiers, A/B via PostHog flags
├─ (auth)/sign-in/[[...]]  sign-up/[[...]]
├─ (app)/                            # authenticated shell: sidebar + topbar + notification bell
│  ├─ dashboard/page.tsx             # 1. Executive Dashboard
│  ├─ command-center/
│  │  ├─ page.tsx                    # run history + "New Analysis" launcher
│  │  └─ [analysisId]/page.tsx       # 2. live Command Center (SSE)
│  ├─ research/
│  │  ├─ page.tsx                    # ticker search + recent memos
│  │  └─ [ticker]/page.tsx           # 3. Research Terminal (tabs: overview|fundamental|technical|news|sentiment|history)
│  ├─ ideas/page.tsx                 # 4. Trade Ideas Center
│  ├─ portfolio/
│  │  ├─ page.tsx                    # 5. Portfolio Intelligence
│  │  └─ import/page.tsx             # CSV wizard
│  ├─ market/page.tsx                # 6. Market Intelligence Hub
│  ├─ agents/page.tsx                # 7. Agent Performance Analytics
│  ├─ lab/page.tsx                   # 8. Strategy Lab (tier-gated, post-MVP)
│  ├─ watchlist/page.tsx
│  ├─ notifications/page.tsx         # full feed
│  └─ settings/{profile|notifications|billing|appearance}/page.tsx
└─ (admin)/admin/
   ├─ page.tsx                       # ops overview: MRR, active analyses, health
   ├─ branding/  users/  billing/  llm/  data-providers/
   ├─ usage/                         # cost dashboards (Langfuse-fed)
   └─ templates/                     # notification template editor
```

Data strategy: RSC fetch for first paint on every page; TanStack Query v5 for client interactivity/polling; mutations via Server Actions or the typed API client. Zustand only for UI state (command-center layout, theme toggle). PWA via Serwist: offline app shell + push receiver.

## 4.2 Command Center component tree (the centerpiece)

```
CommandCenterPage [analysisId]
├─ AnalysisHeader            — ticker, date, status chip, config badge (models/rounds), cost ticker
├─ useAnalysisStream(id)     — EventSource + Last-Event-ID replay → Zustand event store
├─ PipelineVisualizer        — LangGraph node map; states idle→active(pulse)→done(✓)/failed
│  ├─ TeamLane("Analysts")   — Fundamentals · Sentiment · News · Technical (parallel)
│  ├─ TeamLane("Research")   — Bull ⚔ Bear (debate rounds badge) → Research Manager
│  ├─ AgentNode("Trader")
│  ├─ TeamLane("Risk")       — volatility · liquidity · exposure gauges
│  └─ AgentNode("Portfolio Manager")
├─ ReasoningPanel            — tabbed live transcript per agent (agent.reasoning deltas)
├─ DebateView                — bull vs bear two-column transcript, round separators
├─ RiskPanel                 — risk.assessment gauges
├─ VerdictCard               — FiveTierRating + confidence dial + thesis + risks + horizon
│  └─ AgentAccuracyHint      — "PM: 71% hit rate on 4/5+ calls" (decision_outcomes)
└─ DisclaimerFooter          — persistent "research, not investment advice"
```

## 4.3 Shared packages (`packages/ui`)

- **Primitives:** shadcn/ui re-exports themed by tenant CSS vars; `GlassCard` (backdrop-blur surface), `SerifDisplay`, `TabularNumber`.
- **Domain:** `FiveTierRating`, `ConfidenceDial`, `AgentAvatar`, `SignalBadge` (buy/sell/watch), `TickerChip`, `MemoRenderer` (structured output → institutional memo layout), `PriceChart` (TradingView Lightweight Charts wrapper), `AllocationDonut`/`PerfArea` (Recharts), `NotificationBell`, `Disclaimer`.
- **Motion:** Framer Motion micro-interactions only (node pulse, card entrance), all behind `prefers-reduced-motion`.

## 4.4 Theming contract

```ts
// packages/config/theme.ts — persisted per tenant in tenant_branding.theme_tokens
type ThemeTokens = {
  colors: { primary: string; accent: string; surface: string; /* navy, gold, ... */ }
  radii: { card: string; control: string }
  fonts: { display: string; ui: string; mono: string }   // Fraunces / grotesque / tabular mono
  mode: { light: Palette; dark: Palette }                 // "after-hours terminal"
}
```

Root layout resolves tenant by host → emits `<style>:root{--color-primary:...}</style>` + font preloads; Tailwind v4 `@theme` maps utilities onto those variables. Zero hardcoded brand strings — `NEXT_PUBLIC_BRAND_NAME` is only the fallback for the default tenant.
