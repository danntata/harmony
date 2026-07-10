# 2. Database Schema (Multi-Tenant, PostgreSQL 16)

Conventions: every tenant-owned table carries `tenant_id uuid not null references tenants(id)`; UUIDv7 primary keys; `created_at/updated_at timestamptz`; RLS enabled on all tenant tables. Enums shown inline for readability.

```sql
-- ───────────────────────── Tenancy & identity ─────────────────────────

create table tenants (
  id            uuid primary key default uuid_generate_v7(),
  slug          text unique not null,              -- subdomain / path key
  name          text not null,                     -- "Harmony Capital"
  custom_domain text unique,
  status        text not null default 'active',    -- active|suspended
  created_at    timestamptz not null default now()
);

create table tenant_branding (
  tenant_id     uuid primary key references tenants(id) on delete cascade,
  brand_name    text not null,
  logo_light_url text, logo_dark_url text, favicon_url text,
  theme_tokens  jsonb not null default '{}',       -- colors, radii, fonts → CSS vars
  email_from    text,                              -- "Harmony Capital <research@...>"
  email_theme   jsonb not null default '{}',       -- React Email template tokens
  updated_at    timestamptz not null default now()
);

create table users (                               -- mirror of Clerk/Better Auth user
  id            uuid primary key,                  -- = auth provider user id (mapped)
  email         text unique not null,
  display_name  text,
  timezone      text not null default 'UTC',       -- quiet hours, digests
  created_at    timestamptz not null default now()
);

create table memberships (
  tenant_id  uuid not null references tenants(id) on delete cascade,
  user_id    uuid not null references users(id) on delete cascade,
  role       text not null default 'member',       -- viewer|member|admin|super_admin
  primary key (tenant_id, user_id)
);

-- ───────────────────────── Billing & entitlements ─────────────────────

create table subscriptions (
  id                     uuid primary key default uuid_generate_v7(),
  tenant_id              uuid not null references tenants(id),
  user_id                uuid not null references users(id),
  stripe_customer_id     text not null,
  stripe_subscription_id text unique,
  tier                   text not null default 'free',  -- free|pro|professional|institutional
  status                 text not null,                 -- trialing|active|past_due|canceled
  current_period_end     timestamptz,
  updated_at             timestamptz not null default now()
);

create table tier_features (               -- server-side feature gates
  tier         text not null,
  feature_key  text not null,              -- analyses_per_day, strategy_lab, digest, ...
  limit_value  jsonb not null,             -- {"limit": 5} | {"enabled": true}
  primary key (tier, feature_key)
);

-- ───────────────────────── Engine configuration ───────────────────────

create table tenant_llm_configs (
  tenant_id         uuid primary key references tenants(id) on delete cascade,
  llm_provider      text not null default 'anthropic',
  deep_think_llm    text not null,
  quick_think_llm   text not null,
  max_debate_rounds int  not null default 2,
  monthly_spend_cap_usd numeric(10,2),
  extra_config      jsonb not null default '{}',   -- base_url for Ollama/Azure, etc.
  updated_at        timestamptz not null default now()
);

create table tenant_provider_keys (         -- LLM + market-data keys, encrypted at rest
  id           uuid primary key default uuid_generate_v7(),
  tenant_id    uuid not null references tenants(id) on delete cascade,
  provider     text not null,               -- anthropic|openai|alpha_vantage|polygon|...
  encrypted_key bytea not null,             -- AES-GCM via app-level KMS key
  key_last4    text not null,
  created_at   timestamptz not null default now(),
  unique (tenant_id, provider)
);

-- ───────────────────────── Analyses (core domain) ─────────────────────

create table analyses (
  id             uuid primary key default uuid_generate_v7(),
  tenant_id      uuid not null references tenants(id),
  user_id        uuid not null references users(id),
  ticker         text not null,
  trade_date     date not null,
  status         text not null default 'queued',
      -- queued|running|resumed|completed|failed|canceled
  current_node   text,                          -- last LangGraph node reached
  config_snapshot jsonb not null,               -- provider/models/rounds used for this run
  error          text,
  started_at     timestamptz, completed_at timestamptz,
  created_at     timestamptz not null default now()
);
create index on analyses (tenant_id, ticker, trade_date desc);

create table analysis_events (               -- SSE replay log; partition monthly
  id           bigint generated always as identity,
  analysis_id  uuid not null references analyses(id) on delete cascade,
  tenant_id    uuid not null,
  seq          int not null,                  -- Last-Event-ID replay cursor
  event_type   text not null,                 -- see API doc §3.4
  payload      jsonb not null,
  created_at   timestamptz not null default now(),
  primary key (analysis_id, seq)
) partition by range (created_at);

create table agent_outputs (                 -- typed parse of structured outputs
  id           uuid primary key default uuid_generate_v7(),
  analysis_id  uuid not null references analyses(id) on delete cascade,
  tenant_id    uuid not null,
  agent        text not null,
      -- fundamentals|sentiment|news|technical|bull|bear|research_manager
      -- |trader|risk_team|portfolio_manager
  content_md   text not null,                 -- rendered memo body
  structured   jsonb,                         -- typed model dump (v0.2.4 structured out)
  tokens_in int, tokens_out int, cost_usd numeric(10,4), latency_ms int,
  created_at   timestamptz not null default now()
);

create table decisions (                     -- Portfolio Manager verdicts
  id             uuid primary key default uuid_generate_v7(),
  analysis_id    uuid unique not null references analyses(id),
  tenant_id      uuid not null,
  ticker         text not null,
  trade_date     date not null,
  rating         smallint not null check (rating between 1 and 5), -- five-tier scale
  action         text not null,              -- strong_sell|sell|hold|buy|strong_buy
  confidence     numeric(4,3),
  thesis_summary text not null,
  risks          jsonb not null default '[]',
  horizon        text,                       -- e.g. "2-6 weeks"
  created_at     timestamptz not null default now()
);

create table decision_outcomes (             -- reflection loop, refreshed nightly
  decision_id    uuid primary key references decisions(id) on delete cascade,
  tenant_id      uuid not null,
  horizon_days   int not null,
  realized_return numeric(8,4),
  alpha_vs_spy   numeric(8,4),
  outcome        text,                       -- win|loss|neutral|pending
  reflection_md  text,                       -- engine's self-reflection text
  evaluated_at   timestamptz
);

-- optional: pgvector similarity over past research
create table research_embeddings (
  agent_output_id uuid primary key references agent_outputs(id) on delete cascade,
  tenant_id       uuid not null,
  embedding       vector(1536)
);

-- ───────────────────────── Product surface ────────────────────────────

create table watchlists (
  id uuid primary key default uuid_generate_v7(),
  tenant_id uuid not null, user_id uuid not null references users(id),
  name text not null default 'Default',
  created_at timestamptz not null default now()
);
create table watchlist_items (
  watchlist_id uuid not null references watchlists(id) on delete cascade,
  ticker text not null, added_at timestamptz not null default now(),
  primary key (watchlist_id, ticker)
);

create table trade_ideas (                   -- derived from decisions (v1.1)
  id uuid primary key default uuid_generate_v7(),
  tenant_id uuid not null, decision_id uuid references decisions(id),
  ticker text not null, direction text not null,      -- buy|sell|watch
  entry_low numeric(12,4), entry_high numeric(12,4),
  stop_loss numeric(12,4), take_profit numeric(12,4),
  position_size_pct numeric(5,2), confidence numeric(4,3),
  reasoning_md text not null, risk_factors jsonb not null default '[]',
  horizon text, status text not null default 'active', -- active|triggered|expired
  created_at timestamptz not null default now()
);

create table portfolios (
  id uuid primary key default uuid_generate_v7(),
  tenant_id uuid not null, user_id uuid not null references users(id),
  name text not null, base_currency text not null default 'USD',
  source text not null default 'manual',     -- manual|csv|plaid|snaptrade (later)
  created_at timestamptz not null default now()
);
create table holdings (
  id uuid primary key default uuid_generate_v7(),
  portfolio_id uuid not null references portfolios(id) on delete cascade,
  tenant_id uuid not null,
  ticker text not null, quantity numeric(18,6) not null,
  cost_basis numeric(12,4), opened_at date,
  unique (portfolio_id, ticker)
);

-- ───────────────────────── Notifications ──────────────────────────────

create table notification_preferences (
  user_id    uuid not null references users(id) on delete cascade,
  tenant_id  uuid not null,
  notif_type text not null,   -- analysis_complete|signal|price_alert|risk_alert|market_event|digest
  channel    text not null,   -- push|email|in_app|telegram|discord
  enabled    boolean not null default true,
  primary key (user_id, tenant_id, notif_type, channel)
);
create table notification_settings (         -- per-user global knobs
  user_id uuid primary key references users(id) on delete cascade,
  quiet_hours_start time, quiet_hours_end time,   -- interpreted in users.timezone
  max_per_day int default 20,
  digest_cadence text default 'daily'        -- daily|weekly|off
);
create table push_subscriptions (
  id uuid primary key default uuid_generate_v7(),
  user_id uuid not null references users(id) on delete cascade,
  tenant_id uuid not null,
  endpoint text unique not null, p256dh text not null, auth text not null,
  user_agent text, created_at timestamptz not null default now()
);
create table notifications (                 -- in-app feed
  id uuid primary key default uuid_generate_v7(),
  tenant_id uuid not null, user_id uuid not null references users(id),
  notif_type text not null, title text not null, body text not null,
  data jsonb not null default '{}',          -- deep-link payload
  read_at timestamptz, created_at timestamptz not null default now()
);
create index on notifications (user_id, created_at desc) where read_at is null;

-- ───────────────────────── Ops: usage, audit ──────────────────────────

create table usage_ledger (                  -- cost per analysis/user/tenant
  id bigint generated always as identity primary key,
  tenant_id uuid not null, user_id uuid, analysis_id uuid,
  provider text not null, model text not null,
  tokens_in int not null, tokens_out int not null,
  cost_usd numeric(10,4) not null,
  created_at timestamptz not null default now()
);
create index on usage_ledger (tenant_id, created_at);

create table audit_log (
  id bigint generated always as identity primary key,
  tenant_id uuid not null, actor_user_id uuid not null,
  action text not null,                      -- branding.updated, key.rotated, user.role_changed
  target jsonb not null default '{}',
  ip inet, created_at timestamptz not null default now()
);
```

## Row-Level Security

Applied to every tenant table; the API/worker sets the GUC per request/job:

```sql
alter table analyses enable row level security;
create policy tenant_isolation on analyses
  using (tenant_id = current_setting('app.tenant_id')::uuid);
-- repeat per table (generated by a migration helper)
```

```python
# per-request (FastAPI dependency) and per-job (arq startup hook)
await session.execute(text("SET LOCAL app.tenant_id = :tid"), {"tid": tenant_id})
```

A `superadmin` DB role with `BYPASSRLS` is used only by the admin panel service layer, with every access written to `audit_log`.

## GDPR

`users` deletion cascades through memberships, preferences, subscriptions (Stripe customer deleted via API), notifications, portfolios. Analyses are tenant assets: on user delete, `user_id` is nulled and content retained per tenant retention policy; full export endpoint serializes all user-linked rows to JSON.
