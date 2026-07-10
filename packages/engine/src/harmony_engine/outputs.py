"""Typed shapes of the framework's structured outputs (docs/03 §3.5).

These validate what the Research Manager, Trader, and Portfolio Manager
emit — never regex over free text.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field


class ResearchVerdict(BaseModel):
    stance: Literal["bullish", "bearish", "neutral"]
    conviction: float = Field(ge=0, le=1)
    bull_points: list[str]
    bear_points: list[str]


class TradeProposal(BaseModel):
    direction: Literal["buy", "sell", "hold"]
    timing: str
    magnitude_pct: float
    entry_zone: tuple[float, float] | None = None
    stop_loss: float | None = None
    take_profit: float | None = None


class PMDecision(BaseModel):
    rating: Annotated[int, Field(ge=1, le=5)]
    action: Literal["strong_sell", "sell", "hold", "buy", "strong_buy"]
    confidence: float = Field(ge=0, le=1)
    thesis_summary: str
    key_risks: list[str]
    horizon: str
