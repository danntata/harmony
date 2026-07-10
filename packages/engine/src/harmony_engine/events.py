from typing import Any

from pydantic import BaseModel, Field


class EngineEvent(BaseModel):
    """One event in an analysis stream.

    `event` values follow the SSE taxonomy in docs/03-api-design.md §3.4.
    Runners emit domain events (analysis.started through decision.final);
    the worker owns the terminal lifecycle events (analysis.completed/failed).
    """

    event: str
    data: dict[str, Any] = Field(default_factory=dict)
