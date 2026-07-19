"""Strategy scanner (SIH-B): the strategy-first inversion.

Given a `StrategySpec` and a market universe, score how well each market fits
the strategy **right now** — deterministic, keyless, no LLM. This is **Tier 1**
of the two-tier funnel: it ranks the whole universe in seconds so only the top
matches (SIH-C) escalate to the expensive multi-agent debate.

Pure math over structural levels + session + bias, with a human-readable
reason on every contribution. Reuses `classify`/`decimals_for` and the shared
session clock; candles come from `marketdata.get_candles` (real or stub), so a
scan is fully reproducible with no keys.
"""

from datetime import datetime, timezone

from .instruments import classify, decimals_for
from .timeframes import session_status

# Proximity band (fraction of price) within which price "is at" a level, by
# asset class — a metal breathes wider than an FX major, crypto wider still.
PROX_PCT = {"fx": 0.0025, "metal": 0.003, "index": 0.004, "crypto": 0.008,
            "equity": 0.005, "option": 0.01}

_LEVEL_LABELS = {
    "previous_day_high": "previous day high", "previous_day_low": "previous day low",
    "previous_week_high": "previous week high", "previous_week_low": "previous week low",
    "daily_open": "daily open", "weekly_open": "weekly open",
    "monthly_open": "monthly open", "support_resistance_high": "swing high",
    "support_resistance_low": "swing low",
}

# spec concept → which computed structural level(s) it targets
_CONCEPT_TARGETS = {
    "previous_day_high": ("previous_day_high",),
    "previous_day_low": ("previous_day_low",),
    "previous_week_high": ("previous_week_high",),
    "previous_week_low": ("previous_week_low",),
    "daily_open": ("daily_open",),
    "weekly_open": ("weekly_open",),
    "monthly_open": ("monthly_open",),
    "support_resistance": ("support_resistance_high", "support_resistance_low"),
    "order_block": ("support_resistance_high", "support_resistance_low"),
    "fair_value_gap": ("support_resistance_high", "support_resistance_low"),
    "liquidity": ("previous_day_high", "previous_day_low",
                  "previous_week_high", "previous_week_low"),
    "equal_highs": ("previous_week_high", "previous_day_high"),
    "equal_lows": ("previous_week_low", "previous_day_low"),
}

# A curated, liquid default universe across classes. Tenant-configurable; the
# stub covers every symbol keyless so a scan always runs.
DEFAULT_SCAN_UNIVERSE = [
    "EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD",
    "EURJPY", "GBPJPY", "EURGBP",
    "XAUUSD", "XAGUSD",
    "NAS100", "US30", "SPX500", "GER40", "UK100",
    "BTCUSD", "ETHUSD", "SOLUSD",
    "AAPL", "MSFT", "NVDA", "TSLA",
]


def structural_levels(candles: list[dict]) -> dict:
    """Structural reference levels from ascending daily OHLC candles. Uses the
    last ~month; sparse history returns what it can."""
    if len(candles) < 3:
        return {}
    today, yday = candles[-1], candles[-2]
    prior_week = candles[-6:-1] if len(candles) >= 6 else candles[:-1]
    levels = {
        "previous_day_high": float(yday["high"]),
        "previous_day_low": float(yday["low"]),
        "daily_open": float(today["open"]),
        "previous_week_high": max(float(c["high"]) for c in prior_week),
        "previous_week_low": min(float(c["low"]) for c in prior_week),
        "weekly_open": float(candles[-5]["open"]) if len(candles) >= 5 else float(today["open"]),
    }
    if len(candles) >= 21:
        month = candles[-21:]
        levels["monthly_open"] = float(candles[-21]["open"])
        levels["support_resistance_high"] = max(float(c["high"]) for c in month)
        levels["support_resistance_low"] = min(float(c["low"]) for c in month)
    return levels


def _session_active_map(now: datetime) -> dict:
    return {s["name"].lower().replace(" ", "_"): s["active"] for s in session_status(now)}


def match_score(spec: dict, ticker: str, candles: list[dict],
                now: datetime | None = None) -> dict:
    """Score a single market's current fit to the strategy, 0–100, with
    reasons. `spec` is a StrategySpec dict."""
    now = now or datetime.now(timezone.utc)
    asset_class = classify(ticker)
    classes = spec.get("applicable_classes") or []
    if classes and asset_class not in classes:
        return {"score": 0.0, "applicable": False, "reasons": [], "at_levels": []}

    levels = structural_levels(candles)
    if not levels or not candles:
        return {"score": 0.0, "applicable": True,
                "reasons": ["insufficient price history"], "at_levels": []}

    price = float(candles[-1]["close"])
    dp = decimals_for(ticker)
    thresh = PROX_PCT.get(asset_class, 0.005)
    reasons: list[str] = []
    at_levels: list[str] = []

    # 1. level proximity — the essence of a level strategy (0–60)
    wanted = spec.get("key_levels") or []
    hit_points = 0.0
    for concept in wanted:
        best = None
        for lvl_key in _CONCEPT_TARGETS.get(concept, ()):
            if lvl_key not in levels:
                continue
            dist = abs(price - levels[lvl_key]) / price if price else 1.0
            if best is None or dist < best[0]:
                best = (dist, lvl_key)
        if best and best[0] <= thresh:
            dist, lvl_key = best
            hit_points += 1 - dist / thresh  # closer = more
            at_levels.append(concept)
            reasons.append(
                f"price within {dist*100:.2f}% of {_LEVEL_LABELS.get(lvl_key, lvl_key)} "
                f"({round(levels[lvl_key], dp)})"
            )
    level_score = min(60.0, (hit_points / len(wanted)) * 60) if wanted else 0.0

    # 2. session fit (0–20)
    sessions = [s for s in (spec.get("applicable_sessions") or []) if s != "any"]
    if sessions:
        active = _session_active_map(now)
        session_score = 0.0
        for tok in sessions:
            hit = (active.get({"new_york": "new_york", "london": "london"}.get(tok, tok))
                   or (tok == "asia" and (active.get("tokyo") or active.get("sydney"))))
            if hit:
                session_score = 20.0
                reasons.append(f"{tok.replace('_', ' ')} session active")
                break
    else:
        session_score = 10.0  # 'any' session — neutral partial credit

    # 3. bias fit (0–20) — reward a clear daily trend when the spec asks for it
    bias_score = 0.0
    if len(candles) >= 20:
        ma = sum(float(c["close"]) for c in candles[-20:]) / 20
        trend = "bullish" if price >= ma else "bearish"
        if spec.get("direction_bias") == "htf_trend":
            bias_score = min(20.0, (abs(price - ma) / price) / thresh * 10)
            if bias_score >= 5:
                reasons.append(f"daily bias {trend}")
        else:
            bias_score = 10.0

    return {
        "score": round(level_score + session_score + bias_score, 1),
        "applicable": True,
        "reasons": reasons,
        "at_levels": sorted(set(at_levels)),
        "price": round(price, dp),
        "asset_class": asset_class,
    }


def scan_applicability(spec: dict, universe: list[str]) -> str | None:
    """Refuse a scan that can't fit — an explanation, never a bad number
    (mirrors the Alpha Zoo guard). E.g. an equity-only spec on an FX universe."""
    classes = set(spec.get("applicable_classes") or [])
    if not classes:
        return None  # class-agnostic spec fits anything
    universe_classes = {classify(t) for t in universe}
    if not (classes & universe_classes):
        return (
            f"this strategy applies to {', '.join(sorted(classes))}, but the scan "
            f"universe only contains {', '.join(sorted(universe_classes))}. "
            "Add matching instruments to the universe, or broaden the strategy."
        )
    return None


def scan(spec: dict, universe: list[str], candles_by_ticker: dict[str, list[dict]],
         now: datetime | None = None) -> list[dict]:
    """Rank a universe by current fit to the strategy. `candles_by_ticker`
    supplies daily OHLC per symbol (the caller fetches; keeps this pure)."""
    now = now or datetime.now(timezone.utc)
    results = []
    for ticker in universe:
        candles = candles_by_ticker.get(ticker)
        if not candles:
            continue
        m = match_score(spec, ticker, candles, now)
        if not m["applicable"]:
            continue
        results.append({"ticker": ticker, **m})
    results.sort(key=lambda r: (r["score"], r["ticker"]), reverse=True)
    return results
