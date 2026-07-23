"""Daily candles: Alpha Vantage when a key is present, deterministic stub
otherwise; every read goes through a 15-minute Redis cache so N viewers of one
ticker cost one upstream call (docs/12 §12.1).

Lives in the API for now; moves to packages/engine's provider chain when the
framework's data-vendor wiring lands (Phase 1 follow-ups).
"""

import json
import math
import os
import random
from datetime import date, timedelta

import httpx

CACHE_TTL = 900  # 15 min
CANDLE_DAYS = 180


# Class-plausible stub ranges — keep in sync with engine runner.CLASS_PRICING
_STUB_RANGES = {
    "fx": (0.65, 1.60), "metal": (1850.0, 2450.0), "crypto": (18000.0, 85000.0),
    "index": (3800.0, 6200.0), "equity": (20.0, 480.0), "option": (0.5, 40.0),
}


def stub_candles(ticker: str, days: int = CANDLE_DAYS, interval: str = "1d") -> list[dict]:
    """Deterministic random walk per ticker — dev/no-key mode. Class-aware so
    FX charts and FX signal levels live on the same price scale (FX-A);
    interval-aware for the FX-B timeframes (drift scales with bar length)."""
    from datetime import datetime, timezone

    from .instruments import classify, decimals_for
    from .timeframes import MINUTES, last_closed_boundary

    lo, hi = _STUB_RANGES.get(classify(ticker), _STUB_RANGES["equity"])
    dp = decimals_for(ticker)
    rng = random.Random(f"candles:{ticker}:{interval}" if interval != "1d" else f"candles:{ticker}")
    price = rng.uniform(lo, hi)
    out = []

    if interval == "1d":
        day = date.today() - timedelta(days=days)
        step_days = 1
        n_bars = None
    else:
        # ~500 intraday bars ending at the last closed boundary
        n_bars = 500
        end = last_closed_boundary(datetime.now(timezone.utc), interval)
        bar = timedelta(minutes=MINUTES[interval])
        start = end - bar * n_bars

    def emit(stamp: str, scale: float) -> None:
        nonlocal price
        drift = rng.gauss(0.0004 * scale, 0.018 * scale)
        o = price
        c = max(lo * 0.5, o * math.exp(drift))
        wick_hi = max(o, c) * (1 + abs(rng.gauss(0, 0.006 * scale)))
        wick_lo = min(o, c) * (1 - abs(rng.gauss(0, 0.006 * scale)))
        out.append({"time": stamp, "open": round(o, dp), "high": round(wick_hi, dp),
                    "low": round(wick_lo, dp), "close": round(c, dp)})
        price = c

    if interval == "1d":
        while day <= date.today():
            if day.weekday() < 5:
                emit(day.isoformat(), 1.0)
            day += timedelta(days=step_days)
    else:
        scale = (MINUTES[interval] / 1440) ** 0.5  # vol scales with sqrt(time)
        t = start
        while t < end:
            if t.weekday() < 5:
                emit(t.strftime("%Y-%m-%d %H:%M"), scale)
            t += bar
    return out


async def _alpha_vantage_candles(ticker: str, key: str) -> list[dict] | None:
    async with httpx.AsyncClient(timeout=15) as client:
        res = await client.get(
            "https://www.alphavantage.co/query",
            params={
                "function": "TIME_SERIES_DAILY",
                "symbol": ticker,
                "outputsize": "compact",
                "apikey": key,
            },
        )
    if res.status_code != 200:
        return None
    series = res.json().get("Time Series (Daily)")
    if not series:  # unknown symbol, rate-limit note, etc.
        return None
    out = [
        {
            "time": day,
            "open": float(bar["1. open"]),
            "high": float(bar["2. high"]),
            "low": float(bar["3. low"]),
            "close": float(bar["4. close"]),
        }
        for day, bar in series.items()
    ]
    out.sort(key=lambda b: b["time"])
    return out


TD_INTERVALS = {"15m": "15min", "1h": "1h", "4h": "4h", "1d": "1day"}


async def _twelvedata_candles(ticker: str, key: str, interval: str = "1d") -> list[dict] | None:
    """Spot candles for FX/metal pairs (EURUSD → EUR/USD) at any supported
    interval — the genuine spot feed for XAU/XAG (FX-A) and the real intraday
    FX provider (FX-B)."""
    pair = f"{ticker[:3]}/{ticker[3:6]}"
    async with httpx.AsyncClient(timeout=15) as client:
        res = await client.get(
            "https://api.twelvedata.com/time_series",
            params={"symbol": pair, "interval": TD_INTERVALS.get(interval, "1day"),
                    "outputsize": 500 if interval != "1d" else CANDLE_DAYS,
                    "apikey": key},
        )
    if res.status_code != 200:
        return None
    values = res.json().get("values") or []
    if not values:
        return None
    return [
        {
            "time": v["datetime"][:10] if interval == "1d" else v["datetime"][:16],
            "open": float(v["open"]),
            "high": float(v["high"]),
            "low": float(v["low"]),
            "close": float(v["close"]),
        }
        for v in reversed(values)
    ]


async def get_candles(redis, ticker: str, interval: str = "1d") -> dict:
    """Returns {"source": "twelvedata"|"alpha_vantage"|"stub"|"cache", "candles": [...]}

    Intraday (FX-B): Twelve Data serves 15m/1h/4h natively for FX/metals;
    everything else falls back to the deterministic stub. Cache TTL = one
    candle period so identical requests within a bar share one fetch."""
    from .instruments import classify
    from .timeframes import MINUTES

    cache_key = f"candles:{ticker}" if interval == "1d" else f"candles:{ticker}:{interval}"
    cached = await redis.get(cache_key)
    if cached:
        payload = json.loads(cached)
        payload["source"] = "cache"
        return payload

    candles = None
    source = "stub"
    asset_class = classify(ticker)
    from .integrations import resolve as _resolve_key

    td_key = await _resolve_key(redis, "twelvedata") or ""
    if asset_class in ("fx", "metal") and td_key:
        try:
            candles = await _twelvedata_candles(ticker, td_key, interval)
            source = "twelvedata"
        except Exception:  # noqa: BLE001
            candles = None
    if candles is None and interval == "1d" and asset_class in ("equity", "index"):
        av_key = await _resolve_key(redis, "alpha_vantage") or ""
        if av_key:
            try:
                candles = await _alpha_vantage_candles(ticker, av_key)
                source = "alpha_vantage"
            except Exception:  # noqa: BLE001 — any provider hiccup falls back to stub
                candles = None
    payload = (
        {"source": source, "candles": candles}
        if candles
        else {"source": "stub", "candles": stub_candles(ticker, interval=interval)}
    )
    ttl = CACHE_TTL if interval == "1d" else MINUTES[interval] * 60
    await redis.set(cache_key, json.dumps(payload), ex=ttl)
    return payload
