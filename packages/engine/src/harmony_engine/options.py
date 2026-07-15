"""Options support (FX-A): OCC symbol parsing + chain context injection.

An option analysis runs the underlying's analyst profile with an options
context block injected via the framework's ``instrument_context`` hook
(create_initial_state), constraining the Trader toward option-expressible
structures. Chain data via yfinance (free), best-effort.
"""

import logging
import re
from dataclasses import dataclass
from datetime import date

log = logging.getLogger("harmony.engine.options")

_OCC_RE = re.compile(r"^(?P<root>[A-Z]{1,6})(?P<date>\d{6})(?P<right>[CP])(?P<strike>\d{8})$")


@dataclass(frozen=True)
class OptionSpec:
    underlying: str
    expiry: date
    right: str  # C | P
    strike: float

    @property
    def label(self) -> str:
        kind = "call" if self.right == "C" else "put"
        return f"{self.underlying} {self.expiry.isoformat()} {self.strike:g} {kind}"


def parse_occ(symbol: str) -> OptionSpec | None:
    m = _OCC_RE.match(symbol.upper().replace(" ", ""))
    if not m:
        return None
    d = m.group("date")
    return OptionSpec(
        underlying=m.group("root"),
        expiry=date(2000 + int(d[:2]), int(d[2:4]), int(d[4:6])),
        right=m.group("right"),
        strike=int(m.group("strike")) / 1000.0,
    )


def build_option_context(spec: OptionSpec) -> str:
    """Context block for the agents; chain stats appended when fetchable."""
    lines = [
        f"INSTRUMENT: exchange-listed option — {spec.label} (OCC).",
        f"Underlying: {spec.underlying}. Strike: {spec.strike:g}. "
        f"Expiry: {spec.expiry.isoformat()}. Right: {'CALL' if spec.right == 'C' else 'PUT'}.",
        "The final proposal MUST be expressed as an option structure on this "
        "contract (or an explicit spread using it) — premium, breakeven, max "
        "loss — never a bare directional call on the underlying.",
    ]
    try:
        import yfinance as yf

        chain = yf.Ticker(spec.underlying).option_chain(spec.expiry.isoformat())
        table = chain.calls if spec.right == "C" else chain.puts
        row = table.loc[(table["strike"] - spec.strike).abs().idxmin()]
        lines.append(
            "Chain snapshot: "
            f"IV {float(row.get('impliedVolatility', 0)) * 100:.1f}%, "
            f"open interest {int(row.get('openInterest', 0))}, "
            f"volume {int(row.get('volume', 0) or 0)}, "
            f"last {float(row.get('lastPrice', 0)):.2f}."
        )
    except Exception:  # noqa: BLE001 — chain data is enrichment, not a dependency
        lines.append("Chain snapshot unavailable — reason about IV/liquidity qualitatively.")
    return "\n".join(lines)
