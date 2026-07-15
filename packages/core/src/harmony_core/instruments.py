"""Instrument classification, precision, and pip/point arithmetic (FX-A).

Every SL/TP/sizing number in the system flows through this module — the
engine wrapper, signals, valuation, and the UI all render prices at the
precision defined here.

Symbol conventions match the engine's dataflows/symbol_utils.py: broker-style
compact pairs (EURUSD, XAUUSD, optional trailing '+' CFD marker), crypto as
BTCUSD/BTC-USD, Yahoo-native equity/index symbols untouched.
"""

import re
from dataclasses import dataclass
from decimal import Decimal

ISO_CURRENCIES = {
    "USD", "EUR", "GBP", "JPY", "CHF", "AUD", "NZD", "CAD", "SEK", "NOK",
    "DKK", "SGD", "HKD", "MXN", "ZAR", "TRY", "PLN", "CNH", "CNY", "HUF",
    "CZK", "ILS", "THB",
}
METALS = {"XAU", "XAG", "XPT", "XPD"}
CRYPTO_BASES = {
    "BTC", "ETH", "SOL", "XRP", "ADA", "DOGE", "BNB", "DOT", "AVAX", "LTC",
    "LINK", "MATIC", "UNI", "ATOM", "TRX",
}
INDEX_ALIASES = {
    "SPX500", "SPX", "US500", "NAS100", "NDX", "US30", "DJI", "GER40",
    "DAX", "UK100", "FTSE", "JPN225", "NIKKEI",
}
# OCC option symbol: ROOT (1-6 alpha) + YYMMDD + C/P + 8-digit strike
_OCC_RE = re.compile(r"^[A-Z]{1,6}\d{6}[CP]\d{8}$")

ASSET_CLASSES = ("fx", "metal", "crypto", "equity", "index", "option")


def classify(symbol: str) -> str:
    """Classify a broker/user symbol into one of ASSET_CLASSES."""
    s = symbol.upper().strip().rstrip("+")

    if _OCC_RE.match(s.replace(" ", "")):
        return "option"
    if s in INDEX_ALIASES or s.startswith("^"):
        return "index"

    compact = s.replace("-", "").replace("/", "")
    if len(compact) == 6 or (len(compact) == 7 and compact.endswith("USDT")):
        base, quote = compact[:3], compact[3:]
        if base in METALS and (quote in ISO_CURRENCIES or quote == "USDT"):
            return "metal"
        if base in CRYPTO_BASES:
            return "crypto"
        if base in ISO_CURRENCIES and quote in ISO_CURRENCIES:
            return "fx"
    if compact[:3] in CRYPTO_BASES and compact[3:] in ("USD", "USDT", "EUR"):
        return "crypto"
    if compact[:4] in CRYPTO_BASES and compact[4:] in ("USD", "USDT"):
        return "crypto"

    return "equity"  # default: exchange symbols incl. suffixed (0700.HK)


def decimals_for(symbol: str) -> int:
    """Display/storage precision per instrument (5dp FX majors, 3dp JPY
    crosses, 2dp metals/equities, dynamic-ish for crypto)."""
    cls = classify(symbol)
    s = symbol.upper().rstrip("+").replace("-", "").replace("/", "")
    if cls == "fx":
        return 3 if s.endswith("JPY") else 5
    if cls == "metal":
        return 2
    if cls == "crypto":
        return 2 if s.startswith(("BTC", "ETH")) else 4
    return 2  # equity, index, option premium


def pip_size(symbol: str) -> float:
    """The conventional pip/point increment for the instrument."""
    cls = classify(symbol)
    s = symbol.upper().rstrip("+").replace("-", "").replace("/", "")
    if cls == "fx":
        return 0.01 if s.endswith("JPY") else 0.0001
    if cls == "metal":
        return 0.01  # XAU/XAG quoted per point
    if cls == "crypto":
        return 1.0 if s.startswith("BTC") else 0.01
    return 0.01  # equities/indices: a cent/point


def pip_distance(symbol: str, price_a: float, price_b: float) -> float:
    """Distance between two prices in pips/points (always positive)."""
    return round(abs(price_a - price_b) / pip_size(symbol), 1)


@dataclass(frozen=True)
class LotMath:
    """Position-size arithmetic for one instrument."""

    symbol: str
    contract_size: float  # units per 1.0 lot

    def pip_value_per_lot(self, price: float) -> float:
        """Value of one pip for 1.0 lot, in the QUOTE currency."""
        return round(pip_size(self.symbol) * self.contract_size, 6)

    def lots_for_risk(
        self, account_risk: float, stop_pips: float, price: float
    ) -> float:
        """Lots such that stop_pips of adverse move ≈ account_risk (quote ccy)."""
        if stop_pips <= 0:
            raise ValueError("stop distance must be positive")
        per_lot = self.pip_value_per_lot(price) * stop_pips
        return round(account_risk / per_lot, 2) if per_lot else 0.0


def default_contract_size(symbol: str) -> float:
    cls = classify(symbol)
    if cls == "fx":
        return 100_000.0  # standard lot
    if cls == "metal":
        return 100.0  # XAU 100 oz/lot convention
    return 1.0  # equities/crypto: units


def r_multiple(entry: float, stop: float, exit_price: float, direction: str) -> float:
    """Result expressed in R (risk units). direction: buy|sell."""
    risk = abs(entry - stop)
    if risk == 0:
        raise ValueError("entry == stop: no defined risk")
    move = (exit_price - entry) if direction == "buy" else (entry - exit_price)
    return round(move / risk, 2)


def format_price(symbol: str, value: float | Decimal | None) -> str:
    if value is None:
        return "—"
    return f"{float(value):.{decimals_for(symbol)}f}"
