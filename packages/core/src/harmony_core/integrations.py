"""Integrations & Key Registry (PS-A): catalog + resolver.

One place answers "what external credentials does this system consume, who
consumes each, and what value is currently in effect?"

- CATALOG is the audited inventory (the source for docs/integrations.md and
  the admin Integrations page). A unit test greps the codebase for credential
  env reads and asserts each appears here — the catalog cannot silently rot.
- resolve() is what consumers call instead of os.environ directly: a value
  saved in the admin UI wins over the env var, takes effect without a
  restart, and redis only ever holds AES-GCM ciphertext (decryption happens
  in-process with SECRET_ENCRYPTION_KEY, which every backend container has).

Scope note: this registry is DEPLOYMENT-level (it replaces `.env`), so the
table is global and admin-gated rather than tenant-RLS'd. Per-tenant LLM keys
remain in TenantProviderKey; the OANDA practice token remains in
ExecutionConfig — both appear in the catalog as pointer cards so the admin
page stays the single checklist.
"""

import base64
import os

REDIS_PREFIX = "integration:"  # holds AES-GCM ciphertext only, never plaintext

# required_level: required — core journeys break without it
#                 conditional — required only when the named feature is used
#                 optional — enhances, never blocks
CATALOG: list[dict] = [
    # ── LLM providers ────────────────────────────────────────────────────
    {
        "slug": "anthropic", "name": "Anthropic", "category": "LLM providers",
        "env_var": "ANTHROPIC_API_KEY", "required_level": "conditional",
        "condition": "real engine mode / VT agent runs / real extraction",
        "signup_url": "https://console.anthropic.com/",
        "purpose": "LLM for the real TradingAgents engine, the Vibe-Trading agent, and real strategy extraction.",
        "consumers": ["TradingAgents engine (real mode)", "Vibe-Trading agent",
                      "Strategy Hub RealExtractor"],
        "test": "anthropic", "hot_reload": False,
        "reload_note": "engine + sidecar read env at process start — restart worker & vibetrading",
    },
    {
        "slug": "openai", "name": "OpenAI", "category": "LLM providers",
        "env_var": "OPENAI_API_KEY", "required_level": "optional",
        "signup_url": "https://platform.openai.com/",
        "purpose": "Alternative LLM for the same consumers as Anthropic.",
        "consumers": ["TradingAgents engine (real mode)", "Vibe-Trading agent",
                      "Strategy Hub RealExtractor"],
        "test": "openai", "hot_reload": False,
        "reload_note": "engine + sidecar read env at process start — restart worker & vibetrading",
    },
    {
        "slug": "tenant_llm_keys", "name": "Per-tenant LLM keys",
        "category": "LLM providers", "env_var": None, "required_level": "optional",
        "signup_url": None, "pointer": "/admin (Keys tab)",
        "purpose": "Per-tenant provider keys (google, deepseek, openrouter, ollama…) override the deployment defaults per workspace.",
        "consumers": ["TradingAgents engine (per-tenant config)"],
        "test": None, "hot_reload": True,
    },
    # ── Market & macro data ──────────────────────────────────────────────
    {
        "slug": "alpha_vantage", "name": "Alpha Vantage",
        "category": "Market data", "env_var": "ALPHA_VANTAGE_API_KEY",
        "required_level": "required",
        "signup_url": "https://www.alphavantage.co/support/#api-key",
        "purpose": "Equity/index daily candles and quotes; the real engine's default indicator/data path.",
        "consumers": ["charts (equity/index)", "signal evaluator", "scanner",
                      "portfolio pricing", "TradingAgents engine (real mode)"],
        "test": "alpha_vantage", "hot_reload": True,
        "rate_limit_note": "free tier ≈ 25 req/day — the vendor budget guard degrades to stub with a label",
    },
    {
        "slug": "twelvedata", "name": "Twelve Data", "category": "Market data",
        "env_var": "TWELVEDATA_API_KEY", "required_level": "required",
        "signup_url": "https://twelvedata.com/pricing",
        "purpose": "FX/metal candles including intraday (15m/1h/4h) and spot gold — the primary-market price path.",
        "consumers": ["charts (fx/metal)", "intraday timeframes", "signal evaluator",
                      "scanner", "engine spot-gold patch"],
        "test": "twelvedata", "hot_reload": True,
        "rate_limit_note": "free tier ≈ 8 req/min — cache-first; 429 degrades to stub with a label",
    },
    {
        "slug": "fred", "name": "FRED", "category": "Market data",
        "env_var": "FRED_API_KEY", "required_level": "conditional",
        "condition": "real engine macro context",
        "signup_url": "https://fred.stlouisfed.org/docs/api/api_key.html",
        "purpose": "Macro series (rates, yields) for the real engine's macro context. Env pass-through to the engine only.",
        "consumers": ["TradingAgents engine (real mode)"],
        "test": "fred", "hot_reload": False,
        "reload_note": "env pass-through read at engine start — restart worker",
    },
    {
        "slug": "polygon", "name": "Polygon", "category": "Market data",
        "env_var": None, "required_level": "optional",
        "signup_url": "https://polygon.io/", "pointer": "/admin (Keys tab)",
        "purpose": "Alternate equity data vendor (per-tenant, via the Keys tab).",
        "consumers": ["TradingAgents engine (per-tenant config)"],
        "test": None, "hot_reload": True,
    },
    {
        "slug": "finnhub", "name": "Finnhub", "category": "Market data",
        "env_var": None, "required_level": "optional",
        "signup_url": "https://finnhub.io/", "pointer": "/admin (Keys tab)",
        "purpose": "Alternate market-data vendor (per-tenant, via the Keys tab).",
        "consumers": ["TradingAgents engine (per-tenant config)"],
        "test": None, "hot_reload": True,
    },
    # ── Execution (demo/paper only) ──────────────────────────────────────
    {
        "slug": "oanda_practice", "name": "OANDA practice account",
        "category": "Demo execution", "env_var": None,
        "required_level": "conditional", "condition": "FX/metal demo execution",
        "signup_url": "https://www.oanda.com/demo-account/",
        "pointer": "/admin (execution config)",
        "purpose": "Practice-account token for FX/XAU demo orders. Stored encrypted in ExecutionConfig; the adapter is structurally practice-only.",
        "consumers": ["two-tap demo execution", "Demo Portfolio", "automation cohorts"],
        "test": None, "hot_reload": True,
    },
    # ── Internal service auth (generated, not signups) ───────────────────
    {
        "slug": "vt_api_auth", "name": "Vibe-Trading service token",
        "category": "Internal auth", "env_var": "VT_API_AUTH_KEY",
        "required_level": "required", "signup_url": None, "generate": True,
        "purpose": "Bearer auth between Harmony and the internal Vibe-Trading sidecar.",
        "consumers": ["validation worker", "Alpha Zoo", "scanner sidecar calls"],
        "test": "vt_health", "hot_reload": False,
        "reload_note": "shared secret on both sides — restart worker-validation & vibetrading",
    },
    {
        "slug": "operator_token", "name": "Operator API token",
        "category": "Internal auth", "env_var": "OPERATOR_TOKEN",
        "required_level": "conditional", "condition": "Fincept MCP command deck",
        "signup_url": None, "generate": True,
        "purpose": "Bearer token the Fincept deck presents to the Operator MCP API.",
        "consumers": ["operator-api", "Fincept MCP client"],
        "test": None, "hot_reload": False,
        "reload_note": "read at operator-api start — restart operator-api",
    },
    # ── Notifications ────────────────────────────────────────────────────
    {
        "slug": "vapid", "name": "Web Push (VAPID keypair)",
        "category": "Notifications", "env_var": "VAPID_PUBLIC_KEY",
        "required_level": "conditional", "condition": "browser push notifications",
        "signup_url": None, "generate": True,
        "purpose": "Keypair signing Web Push messages (public + private + claim email).",
        "consumers": ["push notification channel", "PWA service worker"],
        "test": "vapid_local", "hot_reload": False,
        "reload_note": "worker + api read env at start — restart api & worker",
    },
    {
        "slug": "resend", "name": "Resend (email)", "category": "Notifications",
        "env_var": "RESEND_API_KEY", "required_level": "conditional",
        "condition": "production email (dev uses MailHog)",
        "signup_url": "https://resend.com/",
        "purpose": "Email delivery for notifications and digests; SMTP_* is the fallback (MailHog in dev).",
        "consumers": ["email notification channel", "daily digest"],
        "test": "resend", "hot_reload": True,
    },
    # ── In-terminal (informational pointers) ─────────────────────────────
    {
        "slug": "fincept_keys", "name": "Fincept in-terminal keys",
        "category": "Fincept Terminal", "env_var": None,
        "required_level": "optional", "signup_url": None,
        "pointer": "Terminal tab → Fincept settings",
        "purpose": "Fincept's own data-connector keys, configured inside the terminal and persisted on its volume — listed here so this page stays the single checklist.",
        "consumers": ["Fincept Terminal"],
        "test": None, "hot_reload": True,
    },
]

# Bootstrap secrets are deliberately NOT registry entries (they gate the app
# itself, incl. decrypting this registry): JWT_SECRET, SECRET_ENCRYPTION_KEY.
BOOTSTRAP_SECRETS = ("JWT_SECRET", "SECRET_ENCRYPTION_KEY")


def catalog_by_slug() -> dict[str, dict]:
    return {e["slug"]: e for e in CATALOG}


# ── degradation matrix: which data key a given run needs ─────────────────
# Maps an (asset_class, is_intraday) run to the integration that supplies its
# real data + a specific, actionable message when that key is absent. Crypto
# has no keyed vendor in our stack (stub only), so it never blocks.

def data_requirement(asset_class: str, timeframe: str) -> tuple[str, str] | None:
    """(integration_slug, actionable_message) the run needs, or None."""
    intraday = timeframe in ("15m", "1h", "4h")
    if asset_class in ("fx", "metal"):
        return ("twelvedata",
                f"{'Intraday ' if intraday else ''}{asset_class.upper()} data "
                "requires a Twelve Data key — Admin → Integrations.")
    if asset_class in ("equity", "index"):
        return ("alpha_vantage",
                f"{asset_class.capitalize()} data requires an Alpha Vantage "
                "key — Admin → Integrations.")
    return None


async def missing_data_key(redis, asset_class: str, timeframe: str) -> str | None:
    """The actionable message if the run's required data key is absent, else
    None. STRICT_DATA_REQUIREMENTS gates whether callers hard-block or just
    label — this only reports the gap."""
    req = data_requirement(asset_class, timeframe)
    if req is None:
        return None
    slug, message = req
    return None if await resolve(redis, slug) else message


# ── resolver: DB-saved value wins over env, hot-reloaded via redis ───────
# The API writes AES-GCM ciphertext to redis on save (PG stays the source of
# truth and repopulates redis on API startup). Consumers decrypt in-process.

_cache: dict[str, tuple[str, str]] = {}  # slug -> (ciphertext_b64, plaintext)


async def resolve(redis, slug: str, env_var: str | None = None) -> str | None:
    """The value in effect for an integration: admin-saved (redis ciphertext,
    decrypted here) if present, else the env var, else None."""
    entry = catalog_by_slug().get(slug)
    env_var = env_var or (entry or {}).get("env_var")
    try:
        blob_b64 = await redis.get(REDIS_PREFIX + slug)
    except Exception:  # noqa: BLE001 — redis blip → env fallback, never crash
        blob_b64 = None
    if blob_b64:
        cached = _cache.get(slug)
        if cached and cached[0] == blob_b64:
            return cached[1]
        try:
            from .secrets import decrypt_secret

            value = decrypt_secret(base64.b64decode(blob_b64))
            _cache[slug] = (blob_b64, value)
            return value
        except Exception:  # noqa: BLE001 — bad blob → env fallback
            pass
    # empty env (compose's `${VAR:-}` default) means unset, not "a key of ''"
    return (os.environ.get(env_var) or None) if env_var else None


async def publish(redis, slug: str, encrypted: bytes | None) -> None:
    """API-side: push ciphertext to redis on save (None clears)."""
    if encrypted is None:
        await redis.delete(REDIS_PREFIX + slug)
    else:
        await redis.set(REDIS_PREFIX + slug, base64.b64encode(encrypted).decode())
    _cache.pop(slug, None)
