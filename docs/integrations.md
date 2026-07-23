# Integrations — the canonical external-credential inventory (PS-A)

Generated from `harmony_core.integrations.CATALOG` (the runtime source of
truth for the admin Integrations page). A unit test greps the codebase for
credential env reads and fails if any is missing from the catalog — this
doc cannot silently rot. Regenerate: `python -m scripts.gen_integrations_doc`
(or copy the generator block from git history of this file).

**Bootstrap secrets (not integrations — they gate the app itself, incl. decrypting the registry):** `JWT_SECRET`, `SECRET_ENCRYPTION_KEY`. Set these in `.env` before first boot; everything else is manageable from Admin → Integrations.

## LLM providers

| Integration | Level | Env var / where | Consumers | Get it |
|---|---|---|---|---|
| **Anthropic** — LLM for the real TradingAgents engine, the Vibe-Trading agent, and real strategy extraction. | conditional — real engine mode / VT agent runs / real extraction | `ANTHROPIC_API_KEY` | TradingAgents engine (real mode) · Vibe-Trading agent · Strategy Hub RealExtractor | [signup](https://console.anthropic.com/) |
| **OpenAI** — Alternative LLM for the same consumers as Anthropic. | optional | `OPENAI_API_KEY` | TradingAgents engine (real mode) · Vibe-Trading agent · Strategy Hub RealExtractor | [signup](https://platform.openai.com/) |
| **Per-tenant LLM keys** — Per-tenant provider keys (google, deepseek, openrouter, ollama…) override the deployment defaults per workspace. | optional | /admin (Keys tab) | TradingAgents engine (per-tenant config) | /admin (Keys tab) |

## Market data

| Integration | Level | Env var / where | Consumers | Get it |
|---|---|---|---|---|
| **Alpha Vantage** — Equity/index daily candles and quotes; the real engine's default indicator/data path. | required | `ALPHA_VANTAGE_API_KEY` | charts (equity/index) · signal evaluator · scanner · portfolio pricing · TradingAgents engine (real mode) | [signup](https://www.alphavantage.co/support/#api-key) |
| **Twelve Data** — FX/metal candles including intraday (15m/1h/4h) and spot gold — the primary-market price path. | required | `TWELVEDATA_API_KEY` | charts (fx/metal) · intraday timeframes · signal evaluator · scanner · engine spot-gold patch | [signup](https://twelvedata.com/pricing) |
| **FRED** — Macro series (rates, yields) for the real engine's macro context. Env pass-through to the engine only. | conditional — real engine macro context | `FRED_API_KEY` | TradingAgents engine (real mode) | [signup](https://fred.stlouisfed.org/docs/api/api_key.html) |
| **Polygon** — Alternate equity data vendor (per-tenant, via the Keys tab). | optional | /admin (Keys tab) | TradingAgents engine (per-tenant config) | [signup](https://polygon.io/) |
| **Finnhub** — Alternate market-data vendor (per-tenant, via the Keys tab). | optional | /admin (Keys tab) | TradingAgents engine (per-tenant config) | [signup](https://finnhub.io/) |

## Demo execution

| Integration | Level | Env var / where | Consumers | Get it |
|---|---|---|---|---|
| **OANDA practice account** — Practice-account token for FX/XAU demo orders. Stored encrypted in ExecutionConfig; the adapter is structurally practice-only. | conditional — FX/metal demo execution | /admin (execution config) | two-tap demo execution · Demo Portfolio · automation cohorts | [signup](https://www.oanda.com/demo-account/) |

## Internal auth

| Integration | Level | Env var / where | Consumers | Get it |
|---|---|---|---|---|
| **Vibe-Trading service token** — Bearer auth between Harmony and the internal Vibe-Trading sidecar. | required | `VT_API_AUTH_KEY` | validation worker · Alpha Zoo · scanner sidecar calls | Generate button |
| **Operator API token** — Bearer token the Fincept deck presents to the Operator MCP API. | conditional — Fincept MCP command deck | `OPERATOR_TOKEN` | operator-api · Fincept MCP client | Generate button |

## Notifications

| Integration | Level | Env var / where | Consumers | Get it |
|---|---|---|---|---|
| **Web Push (VAPID keypair)** — Keypair signing Web Push messages (public + private + claim email). | conditional — browser push notifications | `VAPID_PUBLIC_KEY` | push notification channel · PWA service worker | Generate button |
| **Resend (email)** — Email delivery for notifications and digests; SMTP_* is the fallback (MailHog in dev). | conditional — production email (dev uses MailHog) | `RESEND_API_KEY` | email notification channel · daily digest | [signup](https://resend.com/) |

## Fincept Terminal

| Integration | Level | Env var / where | Consumers | Get it |
|---|---|---|---|---|
| **Fincept in-terminal keys** — Fincept's own data-connector keys, configured inside the terminal and persisted on its volume — listed here so this page stays the single checklist. | optional | Terminal tab → Fincept settings | Fincept Terminal | Terminal tab → Fincept settings |

## Behavior

- **Registry wins over env**: a value saved in Admin → Integrations takes
  precedence over the env var and (for hot-reloadable entries) takes
  effect on the next call — no restart. Entries marked restart-required
  say so honestly on their card.
- **Storage**: AES-GCM in Postgres (`integrations` table, deployment-
  level); redis carries ciphertext only, decryption happens in-process.
- **Test buttons** run the cheapest real verification call per provider
  and record `verified_at` or the specific error.
- **Degradation**: missing required keys produce actionable blocked
  states at the feature (never a generic error); fallback vendors label
  the output (vendor budget guard).
