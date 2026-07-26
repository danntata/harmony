"""Market Intelligence aggregates (docs/07 module 6) + benchmark alpha.

Everything reads through the cached candle chain (stub fallback keeps every
widget rendering with no provider key).

Fear/greed methodology (documented, shown in the UI tooltip):
    score = mean of three 0-100 components
    · breadth   — % of the 11 sector ETFs with a positive 5-day return
    · momentum  — 50 + SPY 10-day return% × 5, clamped 0-100
    · calm      — 100 − annualized SPY 10-day realized vol% × 2.5, clamped
Higher = greed. A simple, reproducible composite — not the CNN index.
"""

import csv
import io
import json
import math
import os
import re
from datetime import date, datetime

import httpx

from .marketdata import get_candles

INDICES = ("SPY", "QQQ", "DIA", "IWM")
SECTORS = {
    "XLK": "Technology", "XLF": "Financials", "XLE": "Energy",
    "XLV": "Health Care", "XLY": "Cons. Discretionary", "XLP": "Cons. Staples",
    "XLI": "Industrials", "XLB": "Materials", "XLU": "Utilities",
    "XLRE": "Real Estate", "XLC": "Communications",
}
EARNINGS_CACHE_TTL = 86_400


def _pct(a: float, b: float) -> float:
    return (b - a) / a * 100 if a else 0.0


def _returns(candles: list[dict], days: int) -> float | None:
    closes = [c["close"] for c in candles]
    if len(closes) < days + 1:
        return None
    return _pct(closes[-(days + 1)], closes[-1])


async def _snapshot(redis, ticker: str) -> dict:
    payload = await get_candles(redis, ticker)
    candles = payload.get("candles") or []
    if len(candles) < 2:
        return {"ticker": ticker, "price": None}
    return {
        "ticker": ticker,
        "price": candles[-1]["close"],
        "day_pct": round(_pct(candles[-2]["close"], candles[-1]["close"]), 2),
        "week_pct": round(_returns(candles, 5) or 0.0, 2),
        "source": payload.get("source"),
    }


async def indices_overview(redis) -> list[dict]:
    return [await _snapshot(redis, t) for t in INDICES]


async def sector_rotation(redis) -> list[dict]:
    out = []
    for etf, name in SECTORS.items():
        snap = await _snapshot(redis, etf)
        snap["sector"] = name
        out.append(snap)
    return sorted(out, key=lambda s: -(s.get("week_pct") or 0))


async def fear_greed(redis) -> dict:
    sectors = await sector_rotation(redis)
    positive = sum(1 for s in sectors if (s.get("week_pct") or 0) > 0)
    breadth = positive / len(sectors) * 100

    spy = (await get_candles(redis, "SPY")).get("candles") or []
    momentum = calm = 50.0
    if len(spy) >= 11:
        ret10 = _returns(spy, 10) or 0.0
        momentum = max(0.0, min(100.0, 50 + ret10 * 5))
        closes = [c["close"] for c in spy[-11:]]
        daily = [math.log(b / a) for a, b in zip(closes, closes[1:])]
        mean = sum(daily) / len(daily)
        vol = math.sqrt(sum((r - mean) ** 2 for r in daily) / len(daily)) * math.sqrt(252) * 100
        calm = max(0.0, min(100.0, 100 - vol * 2.5))

    score = round((breadth + momentum + calm) / 3)
    label = ("extreme fear" if score < 20 else "fear" if score < 40
             else "neutral" if score < 60 else "greed" if score < 80
             else "extreme greed")
    return {
        "score": score,
        "label": label,
        "components": {
            "breadth": round(breadth), "momentum": round(momentum), "calm": round(calm),
        },
        "methodology": (
            "Mean of sector breadth (% of 11 sector ETFs positive over 5d), "
            "SPY 10d momentum, and inverted SPY 10d realized volatility. "
            "Reproducible composite — not the CNN index."
        ),
    }


_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _valid_earnings_row(row: dict) -> bool:
    """A calendar row is only usable with a real ticker and a real ISO date."""
    ticker = row.get("ticker") or ""
    return bool(
        ticker
        and len(ticker) <= 20
        and _ISO_DATE.match(row.get("report_date") or "")
    )


async def earnings_calendar(redis, watchlist: set[str]) -> dict:
    """Alpha Vantage EARNINGS_CALENDAR (CSV, free tier). Cached 24h; degrades
    to an empty list with a note when the key is missing or throttled."""
    cache_key = "earnings:calendar"
    cached = await redis.get(cache_key)
    rows: list[dict] | None = json.loads(cached) if cached else None
    if rows is None:
        rows = []
        from .integrations import resolve as _resolve_key

        key = await _resolve_key(redis, "alpha_vantage") or ""
        if key:
            try:
                async with httpx.AsyncClient(timeout=20) as client:
                    res = await client.get(
                        "https://www.alphavantage.co/query",
                        params={"function": "EARNINGS_CALENDAR",
                                "horizon": "3month", "apikey": key},
                    )
                if res.status_code == 200 and res.text.startswith("symbol"):
                    for record in csv.DictReader(io.StringIO(res.text)):
                        row = {
                            "ticker": (record.get("symbol") or "").strip(),
                            "name": (record.get("name") or "")[:60],
                            "report_date": (record.get("reportDate") or "").strip(),
                        }
                        if _valid_earnings_row(row):
                            rows.append(row)
            except Exception:  # noqa: BLE001 — calendar is best-effort
                rows = []
        await redis.set(cache_key, json.dumps(rows), ex=EARNINGS_CACHE_TTL)

    # Validate on read as well as on write: a cache entry written by an older
    # build (or a throttle response that slipped the guard) must never reach a
    # surface. This is not paranoia — a rate-limit body once cached as
    # {"ticker":"I","name":"n","report_date":"f"} and rendered as a catalyst.
    rows = [r for r in rows if _valid_earnings_row(r)]

    today = date.today().isoformat()
    # Lexical comparison is safe only because every row is now a real
    # ISO date; unvalidated text sorts ABOVE digits and would rank first.
    upcoming = [r for r in rows if r["report_date"] >= today]
    upcoming.sort(key=lambda r: r["report_date"])
    on_watchlist = [r for r in upcoming if r["ticker"] in watchlist][:10]
    return {
        "available": bool(rows),
        "watchlist": on_watchlist,
        "upcoming": upcoming[:20],
    }


# Per-asset-class benchmarks (FX-A): FX/metals grade on raw return — "alpha
# vs SPY" is meaningless for a currency pair; crypto benchmarks against BTC.
CLASS_BENCHMARKS: dict[str, str | None] = {
    "fx": None,
    "metal": None,
    "crypto": "BTC-USD",
    "equity": "SPY",
    "index": "SPY",
    "option": "SPY",
}


def benchmark_for(asset_class: str) -> str | None:
    return CLASS_BENCHMARKS.get(asset_class, "SPY")


async def benchmark_move_between(
    redis, benchmark: str | None, start: datetime, end: datetime
) -> float:
    if benchmark is None:
        return 0.0  # raw-return grading: benchmark contribution is zero
    candles = (await get_candles(redis, benchmark)).get("candles") or []
    window = [c for c in candles if start.date().isoformat() <= c["time"] <= end.date().isoformat()]
    if len(window) < 2:
        return 0.0  # same-day close: benchmark flat
    return round(_pct(window[0]["close"], window[-1]["close"]), 4)


async def spy_move_between(redis, start: datetime, end: datetime) -> float | None:
    return await benchmark_move_between(redis, "SPY", start, end)


def alpha_for(direction: str, realized_move_pct: float, spy_move_pct: float) -> float:
    """realized minus benchmark; a short's benchmark is short-SPY (−spy)."""
    benchmark = -spy_move_pct if direction == "sell" else spy_move_pct
    return round(realized_move_pct - benchmark, 4)
