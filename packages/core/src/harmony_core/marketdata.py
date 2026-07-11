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


def stub_candles(ticker: str, days: int = CANDLE_DAYS) -> list[dict]:
    """Deterministic random walk per ticker — dev/no-key mode."""
    rng = random.Random(f"candles:{ticker}")
    price = rng.uniform(20, 480)
    out = []
    day = date.today() - timedelta(days=days)
    while day <= date.today():
        if day.weekday() < 5:
            drift = rng.gauss(0.0004, 0.018)
            o = price
            c = max(1.0, o * math.exp(drift))
            hi = max(o, c) * (1 + abs(rng.gauss(0, 0.006)))
            lo = min(o, c) * (1 - abs(rng.gauss(0, 0.006)))
            out.append(
                {
                    "time": day.isoformat(),
                    "open": round(o, 2),
                    "high": round(hi, 2),
                    "low": round(lo, 2),
                    "close": round(c, 2),
                }
            )
            price = c
        day += timedelta(days=1)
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


async def get_candles(redis, ticker: str) -> dict:
    """Returns {"source": "alpha_vantage"|"stub"|"cache", "candles": [...]}"""
    cache_key = f"candles:{ticker}"
    cached = await redis.get(cache_key)
    if cached:
        payload = json.loads(cached)
        payload["source"] = "cache"
        return payload

    key = os.environ.get("ALPHA_VANTAGE_API_KEY", "")
    candles = None
    if key:
        try:
            candles = await _alpha_vantage_candles(ticker, key)
        except Exception:  # noqa: BLE001 — any provider hiccup falls back to stub
            candles = None
    payload = (
        {"source": "alpha_vantage", "candles": candles}
        if candles
        else {"source": "stub", "candles": stub_candles(ticker)}
    )
    await redis.set(cache_key, json.dumps(payload), ex=CACHE_TTL)
    return payload
