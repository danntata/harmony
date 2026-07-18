"""Demo-account execution adapters (VT-B). Paper only — by construction.

The release-gate rule this module embodies: **no code path can reach live
money.** The OANDA adapter pins the practice host as a module constant and
takes no host/environment parameter; `validate_broker_config` rejects any
config that names a live host, a live environment, or an unknown broker —
before a client is ever built. Tests assert both.

Design follows Vibe-Trading's fail-closed gate semantics (verified in their
`src/live` package): every order call passes mandate checks + kill switch
first; anything unrecognized is denied.
"""

import hashlib
import os
import random
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

from .instruments import classify, decimals_for

# ── structural practice-only guard ──────────────────────────────────────
# The ONLY broker host this codebase can talk to. There is deliberately no
# parameter, env var, or config field that overrides it. OANDA's live API
# lives on a different host whose name never appears in shipped source
# (CI grep-asserted by test_no_live_code_paths).
OANDA_PRACTICE_HOST = "https://api-fxpractice.oanda.com"

ALLOWED_BROKERS = ("stub", "oanda_practice")

# Substrings that mark a config as live-trading — rejected wherever they
# appear in a broker config's values. Belt over the structural braces.
LIVE_MARKERS = ("fxtrade", "live", "real", "production")


class LiveModeRejected(ValueError):
    """A broker config attempted live-money trading. Always fatal."""


def validate_broker_config(config: dict) -> dict:
    """Gate every broker config before an adapter is constructed.

    Returns the config when it is paper-safe; raises LiveModeRejected
    otherwise. Unknown brokers are denied (fail-closed), and any config value
    containing a live marker is denied regardless of field name — a live host
    parked under an unexpected key still gets caught.
    """
    broker = str(config.get("broker", "")).strip().lower()
    if broker not in ALLOWED_BROKERS:
        raise LiveModeRejected(f"unknown broker '{broker}' — paper brokers only")
    env = str(config.get("environment", "practice")).strip().lower()
    if env not in ("practice", "paper", "demo"):
        raise LiveModeRejected(f"environment '{env}' is not a paper environment")
    for key, value in config.items():
        if key in ("api_token",):  # tokens are opaque; hosts/envs are not
            continue
        if any(marker in str(value).lower() for marker in LIVE_MARKERS):
            raise LiveModeRejected(f"config field '{key}' names a live-trading value")
    if "host" in config or "base_url" in config:
        raise LiveModeRejected("broker host is not configurable — practice host is pinned")
    return config


# ── adapter interface ────────────────────────────────────────────────────


@dataclass
class OrderResult:
    broker_txn_id: str
    status: str  # filled | rejected
    fill_price: float | None
    reason: str | None = None


@dataclass
class BrokerPosition:
    instrument: str
    units: float  # signed: negative = short
    avg_price: float
    unrealized_pnl: float


def oanda_instrument(ticker: str) -> str:
    """EURUSD → EUR_USD, XAUUSD → XAU_USD; already-formatted passes through."""
    s = ticker.upper().rstrip("+").replace("-", "_").replace("/", "_")
    if "_" in s:
        return s
    if len(s) == 6:
        return f"{s[:3]}_{s[3:]}"
    return s


class StubBroker:
    """Deterministic paper broker for CI/dev: same seed discipline as the
    engine stub. Orders fill immediately at the requested reference price
    with a seeded 1-pip-scale slippage; nothing is persisted here (the
    caller owns paper_orders/paper_positions rows)."""

    def __init__(self, config: dict | None = None) -> None:
        validate_broker_config({"broker": "stub", **(config or {})})

    async def place_order(
        self,
        instrument: str,
        units: float,
        reference_price: float,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        idempotency_key: str = "",
    ) -> OrderResult:
        seed = int(hashlib.sha256(f"{instrument}|{units}|{idempotency_key}".encode())
                   .hexdigest()[:8], 16)
        rng = random.Random(seed)
        dp = decimals_for(instrument.replace("_", ""))
        slippage = rng.uniform(-1, 1) * (10 ** -dp) * 2
        fill = round(float(reference_price) + slippage, dp)
        return OrderResult(
            broker_txn_id=f"stub-{seed:08x}", status="filled", fill_price=fill
        )

    async def get_positions(self) -> list[BrokerPosition]:
        return []  # stub positions are tracked in paper_positions directly

    async def get_account(self) -> dict:
        return {"currency": "USD", "balance": 100000.0, "broker": "stub"}


class OandaPracticeBroker:
    """OANDA v20 REST against the PRACTICE host only (see module docstring).

    Constructor takes credentials, never a host. `[!]` real round-trip needs a
    practice account token; the request/response shapes follow OANDA's stable
    v20 contract.
    """

    def __init__(self, config: dict) -> None:
        validate_broker_config({**config, "broker": "oanda_practice"})
        self.token = config["api_token"]
        self.account = config["account_ref"]
        self.base = f"{OANDA_PRACTICE_HOST}/v3/accounts/{self.account}"

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json"}

    async def place_order(
        self,
        instrument: str,
        units: float,
        reference_price: float,  # unused: market order fills at market
        stop_loss: float | None = None,
        take_profit: float | None = None,
        idempotency_key: str = "",
    ) -> OrderResult:
        dp = decimals_for(instrument.replace("_", ""))
        order: dict = {
            "type": "MARKET",
            "instrument": oanda_instrument(instrument),
            "units": str(int(units)),
            "timeInForce": "FOK",
            "positionFill": "DEFAULT",
        }
        if stop_loss is not None:
            order["stopLossOnFill"] = {"price": f"{stop_loss:.{dp}f}"}
        if take_profit is not None:
            order["takeProfitOnFill"] = {"price": f"{take_profit:.{dp}f}"}
        async with httpx.AsyncClient(timeout=20) as client:
            res = await client.post(
                f"{self.base}/orders", json={"order": order},
                headers={**self._headers(),
                         **({"ClientRequestID": idempotency_key} if idempotency_key else {})},
            )
            body = res.json()
            if res.status_code >= 400 or "orderRejectTransaction" in body:
                reject = body.get("orderRejectTransaction", {})
                return OrderResult(
                    broker_txn_id=str(reject.get("id", "")), status="rejected",
                    fill_price=None,
                    reason=reject.get("rejectReason") or body.get("errorMessage"),
                )
            fill = body.get("orderFillTransaction", {})
            return OrderResult(
                broker_txn_id=str(fill.get("id") or body.get("orderCreateTransaction", {}).get("id", "")),
                status="filled" if fill else "rejected",
                fill_price=float(fill["price"]) if fill.get("price") else None,
                reason=None if fill else "order created but not filled (FOK)",
            )

    async def get_positions(self) -> list[BrokerPosition]:
        async with httpx.AsyncClient(timeout=20) as client:
            res = await client.get(f"{self.base}/openPositions", headers=self._headers())
            res.raise_for_status()
            out = []
            for p in res.json().get("positions", []):
                side = p["long"] if float(p["long"]["units"]) != 0 else p["short"]
                out.append(BrokerPosition(
                    instrument=p["instrument"],
                    units=float(side["units"]),
                    avg_price=float(side["averagePrice"]),
                    unrealized_pnl=float(p.get("unrealizedPL", 0)),
                ))
            return out

    async def get_account(self) -> dict:
        async with httpx.AsyncClient(timeout=20) as client:
            res = await client.get(f"{self.base}/summary", headers=self._headers())
            res.raise_for_status()
            a = res.json()["account"]
            return {"currency": a["currency"], "balance": float(a["balance"]),
                    "broker": "oanda_practice"}


def make_broker(config: dict):
    """The single factory every caller uses — the guard runs here too."""
    cfg = validate_broker_config(config)
    if cfg["broker"] == "oanda_practice":
        return OandaPracticeBroker(cfg)
    return StubBroker({k: v for k, v in cfg.items() if k != "broker"})


# ── mandate enforcement (fail-closed, mirrors VT's gate semantics) ──────


DEFAULT_MANDATE = {
    "allowed_instruments": [],  # empty = deny all until configured
    "max_units_per_order": 10000,
    "max_total_exposure_usd": 50000,
    "max_trades_per_day": 10,
}


def check_mandate(
    mandate: dict,
    *,
    instrument: str,
    units: float,
    notional_usd: float,
    open_exposure_usd: float,
    trades_today: int,
    halted: bool,
) -> str | None:
    """Return a denial reason, or None when the order is within mandate.
    Every check fails closed: a missing limit denies."""
    if halted:
        return "kill switch engaged — all demo trading halted"
    allowed = mandate.get("allowed_instruments") or []
    if oanda_instrument(instrument) not in [oanda_instrument(i) for i in allowed]:
        return f"{instrument} is not in the mandate's instrument whitelist"
    max_units = mandate.get("max_units_per_order")
    if max_units is None or abs(units) > float(max_units):
        return f"order size {abs(units):.0f} exceeds per-order limit"
    max_exposure = mandate.get("max_total_exposure_usd")
    if max_exposure is None or open_exposure_usd + notional_usd > float(max_exposure):
        return "order would exceed the mandate's total exposure limit"
    max_trades = mandate.get("max_trades_per_day")
    if max_trades is None or trades_today >= int(max_trades):
        return "daily trade cap reached"
    return None


def position_size_units(
    ticker: str, price: float, account_balance: float, risk_pct: float,
    stop_distance: float,
) -> float:
    """Units such that a stop-out loses ≈risk_pct of balance (USD-quote
    approximation, fine for a demo account).

    Crypto sizes fractionally (0.13 BTC is a position; integer truncation
    zeroed every BTC order — caught by the release-gate matrix); everything
    else stays whole-unit like the brokers expect."""
    if stop_distance <= 0 or price <= 0:
        return 0
    risk_usd = account_balance * (risk_pct / 100.0)
    units = risk_usd / stop_distance
    if classify(ticker) in ("equity", "index"):
        units = min(units, account_balance / price)  # no margin for equities
    if classify(ticker) == "crypto":
        fractional = round(units, 2)
        return fractional if fractional >= 0.01 else 0
    return max(0, int(units))


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def default_execution_config() -> dict:
    """Dev default: stub broker, so the whole flow works keyless in compose."""
    return {"broker": os.environ.get("EXECUTION_BROKER", "stub"),
            "environment": "practice"}


# ── track-record gate (VT-C: automation earns its way in) ───────────────

# Conservative defaults; tenant-configurable via execution_configs.mandate
# under the "automation" key. Fail-closed like everything else here.
GATE_DEFAULTS = {
    "min_closed_trades": 30,
    "min_expectancy": 0.0,          # strictly positive required
    "max_drawdown_usd": 5000.0,     # worst peak-to-trough of cohort equity
}


async def cohort_track_record(session, instrument: str, timeframe: str | None) -> dict:
    """Rolling paper performance for one (instrument, timeframe) cohort,
    computed from closed paper_positions (signal lineage supplies the
    timeframe)."""
    from sqlalchemy import select as _select

    from .models import PaperPosition, Signal

    query = (
        _select(PaperPosition.realized_pnl, PaperPosition.closed_at)
        .join(Signal, Signal.id == PaperPosition.signal_id, isouter=True)
        .where(PaperPosition.status == "closed",
               PaperPosition.instrument == instrument)
        .order_by(PaperPosition.closed_at)
    )
    if timeframe:
        query = query.where(Signal.timeframe == timeframe)
    rows = (await session.execute(query)).all()
    pnls = [float(r.realized_pnl or 0) for r in rows]
    trades = len(pnls)
    wins = sum(1 for p in pnls if p > 0)
    cum = peak = dd = 0.0
    for p in pnls:
        cum += p
        peak = max(peak, cum)
        dd = max(dd, peak - cum)
    return {
        "trades": trades,
        "win_rate": round(wins / trades, 4) if trades else None,
        "expectancy": round(sum(pnls) / trades, 2) if trades else None,
        "realized_pnl": round(sum(pnls), 2),
        "max_drawdown_usd": round(dd, 2),
    }


def gate_check(track: dict, thresholds: dict | None = None) -> str | None:
    """Return a denial reason, or None when the cohort has earned automation.
    Missing thresholds fall back to the conservative defaults; missing track
    numbers deny."""
    t = {**GATE_DEFAULTS, **(thresholds or {})}
    if track["trades"] < int(t["min_closed_trades"]):
        return (f"needs {int(t['min_closed_trades'])} closed paper trades, "
                f"has {track['trades']}")
    if track["expectancy"] is None or track["expectancy"] <= float(t["min_expectancy"]):
        return f"expectancy {track['expectancy']} is not positive"
    if track["max_drawdown_usd"] > float(t["max_drawdown_usd"]):
        return (f"max drawdown ${track['max_drawdown_usd']} exceeds "
                f"${float(t['max_drawdown_usd'])} bound")
    return None


def in_session_window(cohort, now: datetime | None = None) -> bool:
    """UTC hour window; None bounds = always on. Wraps midnight."""
    if cohort.window_start_h is None or cohort.window_end_h is None:
        return True
    hour = (now or utcnow()).hour
    start, end = cohort.window_start_h, cohort.window_end_h
    if start <= end:
        return start <= hour < end
    return hour >= start or hour < end


# ── position lifecycle (Demo Portfolio tracking) ─────────────────────────


async def evaluate_paper_positions(session, redis) -> list[dict]:
    """Advance open paper positions against current prices: refresh
    unrealized P&L, close on TP/SL touch at the level (demo fill model).
    Returns close events with pip + currency P&L for notifications.
    Same price source as the signal evaluator, so both stay consistent."""
    from sqlalchemy import select as _select

    from .instruments import pip_distance
    from .models import PaperPosition
    from .signals import latest_price

    rows = (
        await session.execute(
            _select(PaperPosition).where(PaperPosition.status == "open")
        )
    ).scalars().all()
    events: list[dict] = []
    for p in rows:
        price = await latest_price(redis, p.instrument)
        if price is None:
            continue
        units = float(p.units)
        entry = float(p.entry_price)
        is_long = units > 0
        p.unrealized_pnl = round((price - entry) * units, 2)

        tp = float(p.take_profit) if p.take_profit is not None else None
        sl = float(p.stop_loss) if p.stop_loss is not None else None
        hit_tp = tp is not None and (price >= tp if is_long else price <= tp)
        hit_sl = sl is not None and (price <= sl if is_long else price >= sl)
        if not (hit_tp or hit_sl):
            continue
        # stop wins ties (conservative demo fill model); exit at the level
        close_price = sl if hit_sl else tp
        p.status = "closed"
        p.close_price = close_price
        p.close_reason = "sl" if hit_sl else "tp"
        p.realized_pnl = round((close_price - entry) * units, 2)
        p.unrealized_pnl = None
        p.closed_at = utcnow()
        events.append({
            "position": p,
            "kind": p.close_reason,
            "pips": pip_distance(p.instrument, close_price, entry),
            "pnl": float(p.realized_pnl),
            "close_price": close_price,
        })
    return events
