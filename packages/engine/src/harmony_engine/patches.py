"""Runtime patches to the pinned TradingAgents build (see docs/engine-patches.md).

PATCH 1 — FX precision. Upstream's ``dataflows.y_finance.get_YFin_data_online``
rounds every OHLC column to 2dp "for cleaner display", which destroys pips
(EURUSD 1.08523 → 1.09). Until our upstream PR lands, we replace the function
with a precision-aware equivalent: identical fetch + header shape, decimals
chosen per instrument class. Applied once, idempotently, only when the real
engine loads. The contract test (tests/test_real_contract.py) fails loudly if
upstream renames the function — that is the signal to revisit the patch.

Rule note: docs/08 forbids casual monkey-patching. This one is deliberate,
narrow, documented, and contract-tested — the addendum (FX-A) explicitly
budgets it, paired with an upstream contribution.
"""

import logging
import os
from contextvars import ContextVar
from datetime import datetime

log = logging.getLogger("harmony.engine.patches")

_applied = False

# FX-B: the runner sets the active run's timeframe/as-of before the graph
# executes; the patched fetch reads it to serve interval bars anchored to the
# last CLOSED candle (never a forming bar).
run_context: ContextVar[dict] = ContextVar("harmony_run_context", default={})

_YF_INTERVAL = {"15m": "15m", "1h": "60m", "4h": "60m"}  # 4h resampled from 1h
_LOOKBACK_DAYS = {"15m": 30, "1h": 90, "4h": 180}


def _class_decimals(symbol: str) -> int:
    """Self-contained per-class decimals (engine stays core-independent).
    Mirrors harmony_core.instruments.decimals_for — keep in sync."""
    s = symbol.upper().rstrip("+").replace("-", "").replace("/", "")
    metals = {"XAU", "XAG", "XPT", "XPD"}
    iso = {
        "USD", "EUR", "GBP", "JPY", "CHF", "AUD", "NZD", "CAD", "SEK", "NOK",
        "DKK", "SGD", "HKD", "MXN", "ZAR", "TRY", "PLN", "CNH", "CNY",
    }
    if len(s) == 6 and s[:3] in metals and s[3:] in iso:
        return 2
    if len(s) == 6 and s[:3] in iso and s[3:] in iso:
        return 3 if s.endswith("JPY") else 5
    if s.endswith("=X"):  # already Yahoo-normalized forex
        base = s[:-2]
        return 3 if base.endswith("JPY") else 5
    return 2


def _twelvedata_spot_csv(symbol: str, start_date: str, end_date: str) -> str | None:
    """Daily spot series from Twelve Data as upstream-shaped CSV, or None
    (no key / error) so the caller can fall back to the labeled proxy."""
    import os

    key = os.environ.get("TWELVEDATA_API_KEY", "")
    if not key:
        return None
    try:
        import requests

        pair = f"{symbol[:3]}/{symbol[3:]}"
        res = requests.get(
            "https://api.twelvedata.com/time_series",
            params={"symbol": pair, "interval": "1day", "outputsize": 500,
                    "start_date": start_date, "end_date": end_date,
                    "apikey": key},
            timeout=15,
        )
        values = res.json().get("values") or []
        if not values:
            return None
        rows = [
            f"{v['datetime']},{v['open']},{v['high']},{v['low']},{v['close']},{v['close']},0"
            for v in reversed(values)
        ]
        header = f"# Stock data for {pair} (Twelve Data spot, from {symbol}) "
        header += f"from {start_date} to {end_date}\n"
        header += f"# Total records: {len(rows)}\n"
        header += f"# Data retrieved on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        header += "Date,Open,High,Low,Close,Adj Close,Volume\n"
        return header + "\n".join(rows) + "\n"
    except Exception:  # noqa: BLE001 — spot is best-effort; proxy fallback labels itself
        log.warning("twelvedata spot fetch failed for %s; using futures proxy", symbol)
        return None


def apply_engine_patches() -> None:
    """Idempotent; call before building any real graph."""
    global _applied
    if _applied:
        return

    from tradingagents.dataflows import interface, y_finance
    from tradingagents.dataflows.symbol_utils import normalize_symbol

    original = y_finance.get_YFin_data_online

    def _intraday_csv(symbol, canonical, start_date, end_date) -> str | None:
        """FX-B interval path: fetch 1h/15m bars, resample H4 with proper
        OHLC aggregation, and cut at the as-of anchor (last CLOSED candle)."""
        ctx = run_context.get()
        timeframe = ctx.get("timeframe", "1d")
        if timeframe not in _YF_INTERVAL:
            return None

        import pandas as pd
        import yfinance as yf

        as_of = ctx.get("as_of")  # ISO datetime string (candle close boundary)
        lookback = _LOOKBACK_DAYS[timeframe]
        data = yf.download(
            canonical, period=f"{lookback}d", interval=_YF_INTERVAL[timeframe],
            progress=False, auto_adjust=False, multi_level_index=False,
        )
        if data is None or data.empty:
            return None
        if data.index.tz is not None:
            data.index = data.index.tz_convert("UTC").tz_localize(None)

        if timeframe == "4h":
            offset_h = int(os.environ.get("CANDLE_ALIGNMENT_OFFSET_H", "0"))
            data = (
                data.resample("4h", offset=f"{offset_h}h")
                .agg({"Open": "first", "High": "max", "Low": "min",
                      "Close": "last", "Volume": "sum"})
                .dropna(subset=["Open"])
            )

        if as_of:
            # bars whose CLOSE is at or before the anchor — a bar opening at
            # (anchor - duration) closes exactly at the anchor
            bar_minutes = {"15m": 15, "1h": 60, "4h": 240}[timeframe]
            cutoff = pd.Timestamp(as_of).tz_localize(None) - pd.Timedelta(minutes=bar_minutes)
            data = data[data.index <= cutoff]
        if data.empty:
            return None

        decimals = max(_class_decimals(symbol), 2)
        for col in ("Open", "High", "Low", "Close"):
            if col in data.columns:
                data[col] = data[col].round(decimals)
        label = canonical if canonical == symbol.upper() else f"{canonical} (from {symbol})"
        header = f"# Stock data for {label} — {timeframe} bars"
        header += f" anchored to last closed candle {as_of}\n" if as_of else "\n"
        header += f"# Total records: {len(data)}\n"
        header += f"# Data retrieved on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        return header + data.to_csv()

    def get_YFin_data_online_precise(symbol, start_date, end_date):
        # PATCH 3 — FX-B timeframes: when the active run is intraday, serve
        # interval bars anchored to the last closed candle instead of dailies.
        try:
            intraday = _intraday_csv(symbol, normalize_symbol(symbol), start_date, end_date)
            if intraday is not None:
                return intraday
        except Exception:  # noqa: BLE001 — interval path is best-effort; dailies still work
            log.warning("intraday fetch failed for %s; serving daily bars", symbol)

        # PATCH 2 — spot gold/silver. Upstream maps XAUUSD→GC=F (COMEX
        # futures), which diverges from broker spot. Route to Twelve Data
        # spot when a key exists; otherwise delegate to the futures proxy
        # with an explicit label the report will carry (FX-A DoD).
        stripped = symbol.upper().rstrip("+")
        if stripped[:3] in ("XAU", "XAG") and len(stripped) == 6:
            spot = _twelvedata_spot_csv(stripped, start_date, end_date)
            if spot is not None:
                return spot
            proxy = original(symbol, start_date, end_date)
            return (
                f"# NOTE: spot feed unavailable — priced from COMEX futures proxy "
                f"({'GC=F' if stripped.startswith('XAU') else 'SI=F'}), which can "
                f"diverge from broker spot quotes.\n" + proxy
            )

        decimals = _class_decimals(symbol)
        if decimals <= 2:
            return original(symbol, start_date, end_date)

        # FX path: same fetch + header contract as upstream, without the 2dp
        # rounding. Kept minimal — upstream handles validation for equities.
        import yfinance as yf

        canonical = normalize_symbol(symbol)
        data = yf.download(
            canonical, start=start_date, end=end_date,
            progress=False, auto_adjust=False, multi_level_index=False,
        )
        if data is None or data.empty:
            return original(symbol, start_date, end_date)  # let upstream error paths run
        if data.index.tz is not None:
            data.index = data.index.tz_localize(None)
        for col in ("Open", "High", "Low", "Close", "Adj Close"):
            if col in data.columns:
                data[col] = data[col].round(decimals)
        label = canonical if canonical == symbol.upper() else f"{canonical} (from {symbol})"
        header = f"# Stock data for {label} from {start_date} to {end_date}\n"
        header += f"# Total records: {len(data)}\n"
        header += f"# Data retrieved on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        return header + data.to_csv()

    y_finance.get_YFin_data_online = get_YFin_data_online_precise
    # interface.py imported the name directly — rebind there too.
    if hasattr(interface, "get_YFin_data_online"):
        interface.get_YFin_data_online = get_YFin_data_online_precise

    _applied = True
    log.info("engine patches applied: fx-precision (get_YFin_data_online)")
