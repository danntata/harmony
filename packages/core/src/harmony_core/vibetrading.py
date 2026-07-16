"""Vibe-Trading validation bridge (VT-A): translator, client, conviction.

Every conviction signal gets a second opinion — a real backtest of the setup
in the VT sidecar (HKUDS/Vibe-Trading, MIT, pinned in the Dockerfile). The
sidecar is internal-network-only; the worker is its sole caller.

Contract notes (verified against the pinned build's live OpenAPI spec):
- VT is an AGENTIC backtester: POST /sessions {title, config} → session_id;
  POST /sessions/{id}/messages {content: ≤5000-char strategy description} —
  the agent plans and executes the backtest (needs an LLM key INSIDE the VT
  container; without one, runs fail fast and we mark `unavailable`).
- POST messages returns {message_id, attempt_id}; the run (if the agent
  starts) is GET /runs/{attempt_id} → RunResponse carrying metrics, run_card,
  validation, equity_curve, trade_log, llm_usage. Session status stays
  "active" (it's a conversation, not a run) — poll the RUN, never the session.
- Without a working LLM the attempt dies silently: no run row ever appears
  (verified live). The caller must bound "run never materialized" with a
  start-grace timeout and mark the validation `unavailable`.
- Engine (Forex/Crypto/Equity…) auto-selected by VT from symbol format.
- run_card parsing is tolerant by design: metrics are read with defaults and
  the full raw card is persisted in artifacts — a VT version bump can only
  degrade a metric to NULL, never break the pipeline.
"""

import hashlib
import json
import os
from datetime import date, timedelta

import httpx

from .instruments import classify, decimals_for
from .timeframes import MINUTES

ENGINE_PIN = "0.1.11"  # keep in lockstep with infra/docker/vibetrading.Dockerfile
FORMULA_VERSION = "v1"

# Backtest window per timeframe: enough bars for the stats to mean something
LOOKBACK_DAYS = {"15m": 30, "1h": 90, "4h": 180, "1d": 365}

# Our timeframe token → VT's interval token (identical today; kept explicit
# so a VT rename is a one-line fix caught by golden tests)
VT_TIMEFRAME = {"15m": "15m", "1h": "1h", "4h": "4h", "1d": "1d"}


def vt_symbol(ticker: str) -> str:
    """Our canonical broker symbol → VT loader convention.

    fx/metal: plain six-letter pair (VT's ForexEngine keys on this format);
    crypto: ccxt-style BASE/USDT pair; equity/index/option: unchanged.
    """
    asset_class = classify(ticker)
    s = ticker.upper().rstrip("+")
    if asset_class in ("fx", "metal"):
        return s[:6]
    if asset_class == "crypto":
        base = s.replace("-", "").replace("/", "")
        for quote in ("USDT", "USD"):
            if base.endswith(quote):
                return f"{base[: -len(quote)]}/USDT"
        return f"{base}/USDT"
    return s


def translate_signal(signal: dict) -> dict:
    """Deterministic Harmony signal → VT backtest config (golden-tested).

    `signal` needs: ticker, timeframe, direction, entry_low/high, stop_loss,
    take_profit, position_size_pct.
    """
    ticker = signal["ticker"]
    timeframe = signal.get("timeframe", "1d")
    end = date.today()
    start = end - timedelta(days=LOOKBACK_DAYS[timeframe])
    dp = decimals_for(ticker)

    def _r(v):
        return round(float(v), dp) if v is not None else None

    return {
        "symbol": vt_symbol(ticker),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "strategy": {
            "type": "level_setup_validation",
            "market": classify(ticker),
            "timeframe": VT_TIMEFRAME[timeframe],
            "direction": signal["direction"],
            "entry_zone": [_r(signal.get("entry_low")), _r(signal.get("entry_high"))],
            "stop_loss": _r(signal.get("stop_loss")),
            "take_profit": _r(signal.get("take_profit")),
            "position_size_pct": signal.get("position_size_pct"),
            "validation": ["monte_carlo", "walk_forward"],
        },
    }


def cache_key(signal: dict, engine_version: str = ENGINE_PIN) -> str:
    """Validation cache key: identical setup geometry reuses the prior run;
    a one-pip stop change busts it (rounded at instrument precision)."""
    dp = decimals_for(signal["ticker"])

    def _r(v):
        return round(float(v), dp) if v is not None else None

    material = json.dumps(
        {
            "symbol": vt_symbol(signal["ticker"]),
            "timeframe": signal.get("timeframe", "1d"),
            "direction": signal["direction"],
            "geometry": [
                _r(signal.get("entry_low")), _r(signal.get("entry_high")),
                _r(signal.get("stop_loss")), _r(signal.get("take_profit")),
            ],
            "engine": engine_version,
        },
        sort_keys=True,
    )
    return hashlib.sha256(material.encode()).hexdigest()


def cache_ttl_seconds(timeframe: str) -> int:
    """One candle period of the signal's timeframe."""
    return MINUTES.get(timeframe, 1440) * 60


def parse_run_card(card: dict) -> dict:
    """Tolerant metric extraction; unknown shapes degrade to NULLs, never raise."""

    def pick(*paths, default=None):
        for path in paths:
            node = card
            for key in path.split("."):
                if not isinstance(node, dict) or key not in node:
                    node = None
                    break
                node = node[key]
            if isinstance(node, (int, float)):
                return float(node)
        return default

    win_rate = pick("metrics.win_rate", "win_rate", "performance.win_rate")
    if win_rate is not None and win_rate > 1:
        win_rate /= 100.0  # normalize percent-shaped cards
    mc = pick("validation.monte_carlo.confidence", "monte_carlo.confidence",
              "mc_confidence")
    if mc is not None and mc > 1:
        mc /= 100.0
    return {
        "win_rate": win_rate,
        "expectancy": pick("metrics.expectancy", "expectancy"),
        "max_drawdown_pct": pick("metrics.max_drawdown_pct", "max_drawdown",
                                 "metrics.max_drawdown"),
        "mc_confidence": mc,
        "benchmark_excess": pick("metrics.benchmark_excess", "benchmark_excess",
                                 "metrics.excess_return"),
        "walk_forward": card.get("validation", {}).get("walk_forward")
        if isinstance(card.get("validation"), dict) else None,
    }


def empirical_score(metrics: dict) -> float | None:
    """VT-side empirical score in [0,1] from win rate, MC confidence, drawdown."""
    win_rate = metrics.get("win_rate")
    mc = metrics.get("mc_confidence")
    dd = metrics.get("max_drawdown_pct")
    if win_rate is None and mc is None:
        return None
    parts, weights = [], []
    if win_rate is not None:
        parts.append(max(0.0, min(1.0, win_rate))); weights.append(0.5)
    if mc is not None:
        parts.append(max(0.0, min(1.0, mc))); weights.append(0.3)
    if dd is not None:
        parts.append(max(0.0, 1.0 - min(abs(dd), 50.0) / 50.0)); weights.append(0.2)
    return round(sum(p * w for p, w in zip(parts, weights)) / sum(weights), 4)


def composite_conviction(
    harmony_confidence: float | None, metrics: dict
) -> tuple[float | None, dict]:
    """Versioned blend; components stored separately so a formula bump only
    affects new rows (VT-A DoD). v1: equal-weight blend, configurable via env."""
    empirical = empirical_score(metrics)
    w_harmony = float(os.environ.get("CONVICTION_W_HARMONY", "0.5"))
    w_empirical = float(os.environ.get("CONVICTION_W_EMPIRICAL", "0.5"))
    components = {
        "harmony_confidence": harmony_confidence,
        "vt_empirical": empirical,
        "weights": {"harmony": w_harmony, "empirical": w_empirical},
        "formula_version": FORMULA_VERSION,
    }
    if harmony_confidence is None and empirical is None:
        return None, components
    if empirical is None:
        return round(float(harmony_confidence), 4), components
    if harmony_confidence is None:
        return empirical, components
    total = w_harmony + w_empirical
    score = (float(harmony_confidence) * w_harmony + empirical * w_empirical) / total
    return round(score, 4), components


def build_prompt(config: dict) -> str:
    """Deterministic ≤5000-char strategy message for VT's agent: validate the
    exact setup, no creative license."""
    s = config["strategy"]
    lo, hi = s["entry_zone"]
    return (
        f"Backtest validation of an exact level setup — do not modify the "
        f"levels or invent indicators.\n"
        f"Instrument: {config['symbol']} ({s['market']}). Bars: {s['timeframe']}.\n"
        f"Direction: {s['direction']}. Entry zone: {lo} to {hi}. "
        f"Stop loss: {s['stop_loss']}. Take profit: {s['take_profit']}. "
        f"Fixed position size: {s.get('position_size_pct') or 2}% per trade.\n"
        f"Period: {config['start_date']} to {config['end_date']}.\n"
        f"Rule: enter when price trades into the entry zone in the trade "
        f"direction; exit only at stop or target.\n"
        f"Run Monte Carlo and walk-forward validation and report win rate, "
        f"expectancy, max drawdown, and Monte Carlo confidence."
    )


class VTClient:
    """Thin async client over VT's session/agent API; every method can raise —
    the validation job owns failure semantics (unavailable + retry)."""

    def __init__(self) -> None:
        self.base = os.environ.get("VIBETRADING_URL", "http://vibetrading:8000")
        self.headers = {
            "Authorization": f"Bearer {os.environ.get('VT_API_AUTH_KEY', '')}"
        }

    async def health(self) -> bool:
        async with httpx.AsyncClient(timeout=10) as client:
            res = await client.get(f"{self.base}/health")
            return res.status_code == 200

    async def submit(self, config: dict) -> str:
        """Create a session, send the strategy message → "session:attempt"
        handle (the message response carries the attempt_id synchronously)."""
        async with httpx.AsyncClient(timeout=30) as client:
            # Pre-flight: VT's agent dies SILENTLY without an LLM key (no run
            # row, no error) — fail fast here instead of holding the serialized
            # validation queue for the whole start-grace window per signal.
            res = await client.get(
                f"{self.base}/settings/llm", headers=self.headers
            )
            if res.status_code == 200:
                cfg = res.json()
                if cfg.get("api_key_required") and not cfg.get("api_key_configured"):
                    raise RuntimeError(
                        "VT agent has no LLM key configured "
                        f"(provider={cfg.get('provider')}) — validations are "
                        "credits-gated"
                    )
            res = await client.post(
                f"{self.base}/sessions",
                json={"title": f"harmony-validation {config['symbol']} "
                               f"{config['strategy']['timeframe']}",
                      "config": {}},
                headers=self.headers,
            )
            res.raise_for_status()
            session_id = str(res.json()["session_id"])
            res = await client.post(
                f"{self.base}/sessions/{session_id}/messages",
                json={"content": build_prompt(config)},
                headers=self.headers,
            )
            res.raise_for_status()
            attempt_id = str(res.json()["attempt_id"])
            return f"{session_id}:{attempt_id}"

    async def status(self, handle: str) -> dict:
        """Status of the RUN behind the attempt. A 404 means the agent hasn't
        materialized a run (yet — or ever, if it has no LLM): report `pending`
        and let the caller's start-grace timeout decide."""
        attempt_id = handle.rsplit(":", 1)[-1]
        async with httpx.AsyncClient(timeout=15) as client:
            res = await client.get(
                f"{self.base}/runs/{attempt_id}", headers=self.headers
            )
            if res.status_code == 404:
                return {"status": "pending"}
            res.raise_for_status()
            return res.json()

    async def run_card(self, handle: str) -> dict:
        """RunResponse of the attempt: metrics + run_card + validation +
        curves, merged into one dict for the tolerant parser."""
        attempt_id = handle.rsplit(":", 1)[-1]
        async with httpx.AsyncClient(timeout=30) as client:
            res = await client.get(
                f"{self.base}/runs/{attempt_id}", headers=self.headers
            )
            res.raise_for_status()
            run = res.json()
            merged = dict(run.get("run_card") or {})
            merged.setdefault("metrics", run.get("metrics") or {})
            merged.setdefault("validation", run.get("validation") or {})
            merged["_vt"] = {
                "run_id": run.get("run_id"),
                "equity_curve": run.get("equity_curve"),
                "trade_log": run.get("trade_log"),
                "strategy_spec": run.get("strategy_spec"),
                "llm_usage": run.get("llm_usage"),
            }
            return merged
