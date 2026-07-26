"""Scaffold subset of the schema in docs/02-database-schema.md.

Schema is managed by alembic (infra/migrations); the API container runs
`alembic upgrade head` on boot.
"""

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Seeded default tenant; real tenants are rows created via admin/seed flows.
DEFAULT_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")

ROLES = ("viewer", "member", "admin", "super_admin")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


# ── Tenancy & identity ──────────────────────────────────────────────────


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    slug: Mapped[str] = mapped_column(String(63), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    custom_domain: Mapped[str | None] = mapped_column(String(255), unique=True, default=None)
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class TenantSettings(Base):
    __tablename__ = "tenant_settings"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    brand_name: Mapped[str] = mapped_column(String(120))
    logo_light_url: Mapped[str | None] = mapped_column(Text, default=None)
    logo_dark_url: Mapped[str | None] = mapped_column(Text, default=None)
    # CSS-variable map consumed verbatim by the web root layout (docs/04 §4.4),
    # e.g. {"--steel": "#4A6B8A", "--gold": "#B08A3E"}
    theme_tokens: Mapped[dict] = mapped_column(JSONB, default=dict)
    # PS-B: runtime feature flags (dedupe retirement). Absent name = default.
    feature_flags: Mapped[dict] = mapped_column(JSONB, default=dict)
    retention_days: Mapped[int | None] = mapped_column(Integer, default=None)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str | None] = mapped_column(String(120), default=None)
    timezone: Mapped[str] = mapped_column(String(50), default="UTC")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    mfa_secret: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)  # AES-GCM
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Membership(Base):
    __tablename__ = "memberships"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(20), default="member")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ── Analyses (core domain) ──────────────────────────────────────────────


class Analysis(Base):
    __tablename__ = "analyses"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=DEFAULT_TENANT_ID, index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    ticker: Mapped[str] = mapped_column(String(20))
    asset_class: Mapped[str] = mapped_column(String(10), default="equity", index=True)
    trade_date: Mapped[date] = mapped_column(Date)
    timeframe: Mapped[str] = mapped_column(String(4), default="1d")
    as_of_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    source: Mapped[str] = mapped_column(String(10), default="manual")  # manual|auto|scan
    # SIH-C: set when a strategy scan escalated this ticker into the pipeline
    scan_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("scan_runs.id", ondelete="SET NULL"), default=None, index=True
    )
    status: Mapped[str] = mapped_column(String(20), default="queued")
    current_node: Mapped[str | None] = mapped_column(String(50), default=None)
    config_snapshot: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )


class AnalysisEvent(Base):
    __tablename__ = "analysis_events"

    analysis_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), primary_key=True
    )
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=DEFAULT_TENANT_ID
    )
    event_type: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Report(Base):
    """Persisted structured output of one completed analysis (docs/07 module 3).

    sections: {"fundamentals"|"technical"|"news"|"sentiment": str,
               "debate": [round…], "debate_verdict": {...}, "proposal": {...},
               "risk": {...}}
    decision: the decision.final payload (five-tier rating preserved).
    """

    __tablename__ = "reports"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), unique=True
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    ticker: Mapped[str] = mapped_column(String(20), index=True)
    asset_class: Mapped[str] = mapped_column(String(10), default="equity", index=True)
    trade_date: Mapped[date] = mapped_column(Date)
    sections: Mapped[dict] = mapped_column(JSONB, default=dict)
    decision: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Watchlist(Base):
    __tablename__ = "watchlists"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(80), default="Default")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class WatchlistItem(Base):
    __tablename__ = "watchlist_items"

    watchlist_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("watchlists.id", ondelete="CASCADE"), primary_key=True
    )
    ticker: Mapped[str] = mapped_column(String(20), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    timeframe: Mapped[str] = mapped_column(String(4), default="1d")
    auto_analyze: Mapped[bool] = mapped_column(Boolean, default=False)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ── Portfolio Intelligence (docs/07 module 5) ──────────────────────────


class Portfolio(Base):
    __tablename__ = "portfolios"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80), default="My Portfolio")
    base_currency: Mapped[str] = mapped_column(String(3), default="USD")
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual|csv
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Holding(Base):
    __tablename__ = "holdings"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("portfolios.id", ondelete="CASCADE"), index=True
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    ticker: Mapped[str] = mapped_column(String(20))
    quantity: Mapped[float] = mapped_column(Numeric(18, 6))
    cost_basis: Mapped[float | None] = mapped_column(Numeric(14, 4), default=None)  # per share
    # User-supplied until a fundamentals provider fills it (docs/08 §8.4)
    sector: Mapped[str] = mapped_column(String(40), default="Unassigned")
    opened_at: Mapped[date | None] = mapped_column(Date, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PortfolioSnapshot(Base):
    """Daily valuation for performance curves / Sharpe (worker cron)."""

    __tablename__ = "portfolio_snapshots"

    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("portfolios.id", ondelete="CASCADE"), primary_key=True
    )
    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    total_value: Mapped[float] = mapped_column(Numeric(16, 2))
    total_cost: Mapped[float | None] = mapped_column(Numeric(16, 2), default=None)
    positions: Mapped[dict] = mapped_column(JSONB, default=dict)  # {ticker: value}
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ── Trade Ideas / signals (docs/07 module 4) ───────────────────────────

SIGNAL_STATUSES = ("active", "triggered", "stopped", "expired")


class Signal(Base):
    """A trade idea derived from a completed decision (rating + confidence
    thresholds); lifecycle active → triggered | stopped | expired, with the
    realized move recorded for Phase 10 accuracy stats.
    """

    __tablename__ = "signals"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), unique=True
    )
    ticker: Mapped[str] = mapped_column(String(20), index=True)
    asset_class: Mapped[str] = mapped_column(String(10), default="equity", index=True)
    direction: Mapped[str] = mapped_column(String(10))  # buy|sell|watch
    timeframe: Mapped[str] = mapped_column(String(4), default="1d")
    as_of_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    rating: Mapped[int] = mapped_column(Integer)
    confidence: Mapped[float | None] = mapped_column(Numeric(4, 3), default=None)
    entry_low: Mapped[float | None] = mapped_column(Numeric(18, 6), default=None)
    entry_high: Mapped[float | None] = mapped_column(Numeric(18, 6), default=None)
    stop_loss: Mapped[float | None] = mapped_column(Numeric(18, 6), default=None)
    take_profit: Mapped[float | None] = mapped_column(Numeric(18, 6), default=None)
    position_size_pct: Mapped[float | None] = mapped_column(Numeric(5, 2), default=None)
    reasoning: Mapped[str] = mapped_column(Text, default="")
    risk_factors: Mapped[list] = mapped_column(JSONB, default=list)
    horizon: Mapped[str | None] = mapped_column(String(40), default=None)
    price_at_signal: Mapped[float | None] = mapped_column(Numeric(18, 6), default=None)
    status: Mapped[str] = mapped_column(String(15), default="active", index=True)
    # one-shot alert flags (entry-zone reached / stop proximity)
    notified_entry: Mapped[bool] = mapped_column(Boolean, default=False)
    notified_stop: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    close_price: Mapped[float | None] = mapped_column(Numeric(18, 6), default=None)
    realized_move_pct: Mapped[float | None] = mapped_column(Numeric(8, 4), default=None)
    # realized minus benchmark over the same window (shorts benchmark −SPY)
    alpha_vs_spy: Mapped[float | None] = mapped_column(Numeric(8, 4), default=None)
    outcome: Mapped[str | None] = mapped_column(String(10), default=None)  # win|loss|neutral
    # FIN-B operator judgment (separate axis from lifecycle status):
    # approve | reject | needs_review | escalate | archive; reject excludes
    # the signal from automation eligibility (re-checked at placement).
    operator_status: Mapped[str | None] = mapped_column(String(15), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OperatorNote(Base):
    """FIN-B: versioned operator annotations on a signal — institutional
    memory ("operator overrode; here's why; here's what happened"). Insert-
    only; surfaced on the signal card, audit thread, and analytics."""

    __tablename__ = "operator_notes"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    signal_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("signals.id", ondelete="CASCADE"), index=True
    )
    author: Mapped[str] = mapped_column(String(80))  # operator identity/token name
    kind: Mapped[str] = mapped_column(String(15), default="note")  # note|status_change
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ── Strategy Lab (docs/07 module 8) ────────────────────────────────────


class Strategy(Base):
    """Saved strategy config; edits create a new version (same name)."""

    __tablename__ = "strategies"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    version: Mapped[int] = mapped_column(Integer, default=1)
    # {tickers: [..], cadence: weekly|monthly, max_debate_rounds: 1-3,
    #  min_rating: 4, sizing: equal_weight}
    params: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class StrategySpec(Base):
    """SIH-A: structured knowledge extracted from an ingested strategy (a
    document, Pine script, screenshot, or pasted idea). Versioned like
    Strategy — edits create a new version. The scanner (SIH-B) consumes this."""

    __tablename__ = "strategy_specs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(120))
    version: Mapped[int] = mapped_column(Integer, default=1)
    source_kind: Mapped[str] = mapped_column(String(12))  # pdf|pine|image|paste|…
    source_filename: Mapped[str | None] = mapped_column(String(200), default=None)
    summary: Mapped[str] = mapped_column(Text, default="")
    key_levels: Mapped[list] = mapped_column(JSONB, default=list)
    entry_logic: Mapped[str] = mapped_column(String(30), default="discretionary")
    confirmation: Mapped[str | None] = mapped_column(String(30), default=None)
    direction_bias: Mapped[str | None] = mapped_column(String(30), default=None)
    applicable_classes: Mapped[list] = mapped_column(JSONB, default=list)
    applicable_sessions: Mapped[list] = mapped_column(JSONB, default=list)
    rr_target: Mapped[float | None] = mapped_column(Numeric(6, 2), default=None)
    raw_concepts: Mapped[dict] = mapped_column(JSONB, default=dict)
    extraction_mode: Mapped[str] = mapped_column(String(10), default="stub")
    extraction_confidence: Mapped[float | None] = mapped_column(
        Numeric(4, 2), default=None
    )
    needs_review: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class ScanRun(Base):
    """SIH-B: one strategy-first market scan. Ranks a universe by current fit
    to a StrategySpec (Tier 1 of the funnel). The top matches escalate to the
    analysis pipeline in SIH-C."""

    __tablename__ = "scan_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    spec_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("strategy_specs.id", ondelete="SET NULL"), default=None
    )
    spec_title: Mapped[str] = mapped_column(String(120), default="")
    universe: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(12), default="queued", index=True)
    progress_done: Mapped[int] = mapped_column(Integer, default=0)
    progress_total: Mapped[int] = mapped_column(Integer, default=0)
    results: Mapped[list | None] = mapped_column(JSONB, default=None)  # ranked
    top_k: Mapped[int] = mapped_column(Integer, default=5)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )


class Backtest(Base):
    __tablename__ = "backtests"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    strategy_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("strategies.id", ondelete="SET NULL"), default=None
    )
    params: Mapped[dict] = mapped_column(JSONB, default=dict)  # snapshot at run
    status: Mapped[str] = mapped_column(String(15), default="queued", index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)  # 0-100
    estimated_cost_usd: Mapped[float | None] = mapped_column(Numeric(10, 2), default=None)
    actual_cost_usd: Mapped[float | None] = mapped_column(Numeric(10, 2), default=None)
    # {equity_curve: [{date, value}], spy_curve: [...], win_rate, max_drawdown_pct,
    #  total_return_pct, spy_return_pct, decisions: [...]}
    result: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )


class SignalValidation(Base):
    """VT sidecar second opinion for one signal (VT-A). The signal's own
    fields are never overwritten; conviction components are stored so the
    composite score is reproducible after formula bumps."""

    __tablename__ = "signal_validations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    signal_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("signals.id", ondelete="CASCADE"), unique=True
    )
    status: Mapped[str] = mapped_column(String(15), default="pending", index=True)
    vt_run_id: Mapped[str | None] = mapped_column(String(80), default=None)
    cache_key: Mapped[str | None] = mapped_column(String(64), default=None, index=True)
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False)
    validated_against_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    win_rate: Mapped[float | None] = mapped_column(Numeric(5, 4), default=None)
    expectancy: Mapped[float | None] = mapped_column(Numeric(10, 4), default=None)
    max_drawdown_pct: Mapped[float | None] = mapped_column(Numeric(8, 4), default=None)
    mc_confidence: Mapped[float | None] = mapped_column(Numeric(5, 4), default=None)
    benchmark_excess: Mapped[float | None] = mapped_column(Numeric(10, 4), default=None)
    walk_forward: Mapped[dict | None] = mapped_column(JSONB, default=None)
    artifacts: Mapped[dict] = mapped_column(JSONB, default=dict)
    conviction_score: Mapped[float | None] = mapped_column(Numeric(5, 4), default=None)
    conviction_components: Mapped[dict] = mapped_column(JSONB, default=dict)
    formula_version: Mapped[str | None] = mapped_column(String(10), default=None)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )


# ── Admin: engine config, provider keys, templates, audit (docs/08) ────


class TenantLLMConfig(Base):
    __tablename__ = "tenant_llm_configs"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    llm_provider: Mapped[str] = mapped_column(String(30), default="anthropic")
    deep_think_llm: Mapped[str] = mapped_column(String(80), default="claude-fable-5")
    quick_think_llm: Mapped[str] = mapped_column(
        String(80), default="claude-haiku-4-5-20251001"
    )
    max_debate_rounds: Mapped[int] = mapped_column(Integer, default=2)
    monthly_spend_cap_usd: Mapped[float | None] = mapped_column(
        Numeric(10, 2), default=None
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class TenantProviderKey(Base):
    """LLM/data-provider API keys, AES-GCM encrypted at rest (write-only API)."""

    __tablename__ = "tenant_provider_keys"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(40))
    encrypted_key: Mapped[bytes] = mapped_column(LargeBinary)
    key_last4: Mapped[str] = mapped_column(String(4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ── VT-B: demo execution (paper only — release gate) ────────────────────


class ExecutionConfig(Base):
    """Tenant broker profile. `broker` is constrained to paper brokers at the
    adapter layer (harmony_core.execution.validate_broker_config); the token
    is AES-GCM encrypted like provider keys."""

    __tablename__ = "execution_configs"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    broker: Mapped[str] = mapped_column(String(30), default="stub")
    account_ref: Mapped[str | None] = mapped_column(String(80), default=None)
    encrypted_token: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
    token_last4: Mapped[str | None] = mapped_column(String(4), default=None)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # paper-only mandate limits (fail-closed: missing key denies)
    mandate: Mapped[dict] = mapped_column(JSONB, default=dict)
    halted: Mapped[bool] = mapped_column(Boolean, default=False)  # kill switch
    halted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class PaperOrder(Base):
    """One demo order: user → signal → broker transaction, append-only.
    Created ONLY by the confirm step of the two-tap flow (test-asserted)."""

    __tablename__ = "paper_orders"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    signal_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("signals.id", ondelete="SET NULL"), default=None
    )
    idempotency_key: Mapped[str] = mapped_column(String(64), unique=True)
    broker: Mapped[str] = mapped_column(String(30))
    instrument: Mapped[str] = mapped_column(String(20), index=True)
    direction: Mapped[str] = mapped_column(String(4))  # buy | sell
    units: Mapped[float] = mapped_column(Numeric(14, 2))
    reference_price: Mapped[float | None] = mapped_column(Numeric(18, 6), default=None)
    stop_loss: Mapped[float | None] = mapped_column(Numeric(18, 6), default=None)
    take_profit: Mapped[float | None] = mapped_column(Numeric(18, 6), default=None)
    risk_pct: Mapped[float | None] = mapped_column(Numeric(5, 2), default=None)
    status: Mapped[str] = mapped_column(String(12), default="placed")  # placed|filled|rejected
    broker_txn_id: Mapped[str | None] = mapped_column(String(60), default=None)
    fill_price: Mapped[float | None] = mapped_column(Numeric(18, 6), default=None)
    reject_reason: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )


class AutomationCohort(Base):
    """VT-C: opt-in scheduled paper execution per (instrument, timeframe)
    cohort. Enabling is gated server-side on the cohort's paper track record
    (N≥30 closed trades, positive expectancy, drawdown in bound) — the gate
    re-runs at every auto-placement, not just at enable time."""

    __tablename__ = "automation_cohorts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    instrument: Mapped[str] = mapped_column(String(20))
    timeframe: Mapped[str] = mapped_column(String(4), default="1d")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    max_auto_per_day: Mapped[int] = mapped_column(Integer, default=3)
    risk_pct: Mapped[float] = mapped_column(Numeric(5, 2), default=0.5)
    # UTC session window; orders outside it are skipped (None = always)
    window_start_h: Mapped[int | None] = mapped_column(Integer, default=None)
    window_end_h: Mapped[int | None] = mapped_column(Integer, default=None)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), default=None)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    __table_args__ = (
        UniqueConstraint("tenant_id", "instrument", "timeframe",
                         name="uq_automation_cohort"),
    )


class PaperPosition(Base):
    """Open/closed demo positions rolled up from fills; the Demo Portfolio
    surface and VT-C's outcome loop read these. Never commingled with the
    Phase 6 tracked real holdings."""

    __tablename__ = "paper_positions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    signal_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("signals.id", ondelete="SET NULL"), default=None
    )
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("paper_orders.id", ondelete="SET NULL"), default=None
    )
    instrument: Mapped[str] = mapped_column(String(20), index=True)
    direction: Mapped[str] = mapped_column(String(4))
    units: Mapped[float] = mapped_column(Numeric(14, 2))
    entry_price: Mapped[float] = mapped_column(Numeric(18, 6))
    stop_loss: Mapped[float | None] = mapped_column(Numeric(18, 6), default=None)
    take_profit: Mapped[float | None] = mapped_column(Numeric(18, 6), default=None)
    status: Mapped[str] = mapped_column(String(8), default="open", index=True)  # open|closed
    close_price: Mapped[float | None] = mapped_column(Numeric(18, 6), default=None)
    close_reason: Mapped[str | None] = mapped_column(String(20), default=None)  # tp|sl|manual|halt
    realized_pnl: Mapped[float | None] = mapped_column(Numeric(14, 2), default=None)
    unrealized_pnl: Mapped[float | None] = mapped_column(Numeric(14, 2), default=None)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )


class AlphaBenchmark(Base):
    """VT-D: one Alpha Zoo bench/compare run against a supported universe.
    The pinned sidecar benches fixed universes (sp500 / csi300 / btc-usdt) —
    arbitrary watchlist universes are an upstream contribution, not a fudge."""

    __tablename__ = "alpha_benchmarks"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(10), default="bench")  # bench|compare
    zoo: Mapped[str | None] = mapped_column(String(30), default=None)
    alpha_ids: Mapped[list | None] = mapped_column(JSONB, default=None)  # compare
    universe: Mapped[str] = mapped_column(String(30))
    period: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(12), default="queued", index=True)
    # queued | running | completed | failed
    vt_job_id: Mapped[str | None] = mapped_column(String(40), default=None)
    progress_done: Mapped[int] = mapped_column(Integer, default=0)
    progress_total: Mapped[int] = mapped_column(Integer, default=0)
    results: Mapped[list | None] = mapped_column(JSONB, default=None)  # ranked rows
    error: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )


class JournalUpload(Base):
    """VT-D Shadow Account: one uploaded broker journal. PII — RLS'd,
    user-scoped, dies with the account (FK CASCADE). Profile (incl. the four
    bias diagnostics) and the Harmony adherence comparison are stored on the
    row; raw trades live in journal_trades for recompute + the credits-gated
    VT deep-dive."""

    __tablename__ = "journal_uploads"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    filename: Mapped[str] = mapped_column(String(200))
    consent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    warnings: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(12), default="analyzed")
    profile: Mapped[dict] = mapped_column(JSONB, default=dict)
    adherence: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class JournalTrade(Base):
    __tablename__ = "journal_trades"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    upload_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("journal_uploads.id", ondelete="CASCADE"), index=True
    )
    instrument: Mapped[str] = mapped_column(String(20))
    direction: Mapped[str] = mapped_column(String(4))
    units: Mapped[float | None] = mapped_column(Numeric(16, 2), default=None)
    entry_price: Mapped[float] = mapped_column(Numeric(18, 6))
    exit_price: Mapped[float | None] = mapped_column(Numeric(18, 6), default=None)
    entry_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    exit_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    pnl: Mapped[float | None] = mapped_column(Numeric(14, 2), default=None)


class Integration(Base):
    """PS-A: one stored external-credential value, keyed by catalog slug.

    Deployment-level (replaces `.env`), so deliberately GLOBAL — no tenant_id,
    no RLS — and admin-gated at the API. Per-tenant LLM keys stay in
    TenantProviderKey; the OANDA token stays in ExecutionConfig."""

    __tablename__ = "integrations"

    slug: Mapped[str] = mapped_column(String(40), primary_key=True)
    encrypted_value: Mapped[bytes] = mapped_column(LargeBinary)
    value_last4: Mapped[str | None] = mapped_column(String(4), default=None)
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    verify_error: Mapped[str | None] = mapped_column(Text, default=None)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class FilterPreset(Base):
    """PS-D: a named, saved filter — per user, tenant-scoped (RLS). `query` is
    the URL query string (the filter state IS the URL, so a preset renders
    identically from its shared link). `alert` opts the preset into
    notify-on-new-match (PS-D task 4)."""

    __tablename__ = "filter_presets"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    entity: Mapped[str] = mapped_column(String(20), default="signals")
    query: Mapped[str] = mapped_column(Text, default="")
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    alert: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class StrategyConversation(Base):
    """Multi-turn strategy refinement (Strategy Studio).

    Turns are held as JSONB rather than a child table on purpose: they are
    always read as a whole conversation, never queried across, and the whole
    point is that turn N's meaning depends on turns 1..N-1. Each turn records
    the spec that turn produced, so a conversation is also the audit trail of
    how a strategy was arrived at.

    turns: [{role: "user"|"agent", body: str, spec: {...}|null,
             backtest: {...}|null, at: iso}]
    """

    __tablename__ = "strategy_conversations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(120), default="Untitled strategy")
    turns: Mapped[list] = mapped_column(JSONB, default=list)
    # the current working draft — the newest turn's spec, denormalised so the
    # list view does not have to parse every conversation's turn array
    spec: Mapped[dict] = mapped_column(JSONB, default=dict)
    spec_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), default=None
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class NotificationTemplate(Base):
    """Tenant override for notification copy; absent row = platform default."""

    __tablename__ = "notification_templates"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    notif_type: Mapped[str] = mapped_column(String(40), primary_key=True)
    title_tmpl: Mapped[str] = mapped_column(Text)
    body_tmpl: Mapped[str] = mapped_column(Text)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), default=None)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class AuditLog(Base):
    """Insert-only (DB grant enforces immutability for the app role)."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ── Notifications (docs/10) ────────────────────────────────────────────

NOTIF_TYPES = ("analysis_complete", "analysis_failed", "signal", "price_alert",
               "digest", "execution")
OPT_IN_NOTIF_TYPES = {"digest"}  # absent preference row = OFF (everything else = ON)
CHANNELS = ("in_app", "push", "email")


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    notif_type: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSONB, default=dict)  # deep-link payload
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class NotificationPreference(Base):
    """Absent row = default enabled; a row exists only to turn a pair off."""

    __tablename__ = "notification_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    notif_type: Mapped[str] = mapped_column(String(40), primary_key=True)
    channel: Mapped[str] = mapped_column(String(20), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class NotificationSettings(Base):
    __tablename__ = "notification_settings"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    quiet_hours_start: Mapped[int | None] = mapped_column(Integer, default=None)  # 0-23 local
    quiet_hours_end: Mapped[int | None] = mapped_column(Integer, default=None)
    max_per_day: Mapped[int] = mapped_column(Integer, default=20)


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(Text)
    auth: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# Tables subject to row-level security (owner is FORCEd too; see migrations).
RLS_TABLES = (
    "analyses",
    "analysis_events",
    "reports",
    "watchlists",
    "watchlist_items",
    "notifications",
    "portfolios",
    "holdings",
    "portfolio_snapshots",
    "tenant_llm_configs",
    "tenant_provider_keys",
    "notification_templates",
    "audit_log",
    "signals",
    "signal_validations",
    "strategies",
    "backtests",
    "execution_configs",
    "paper_orders",
    "paper_positions",
    "automation_cohorts",
    "alpha_benchmarks",
    "journal_uploads",
    "journal_trades",
    "operator_notes",
    "strategy_specs",
    "scan_runs",
)
