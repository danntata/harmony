"""PS-F — event compaction (DB-growth control).

`agent.reasoning` deltas dominate the event table (already a third of the DB in
dev; 10–50× under real LLM output). Compaction drops reasoning deltas older
than a window while KEEPING `agent.completed` summaries, `decision.final`, and
every lifecycle event — so persisted reports and a summary-level replay stay
intact. Distinct from GDPR retention (which deletes everything for opted-in
tenants); this is unconditional growth control.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import delete

from .models import AnalysisEvent

# events safe to drop for growth control (streaming deltas, not summaries)
COMPACTABLE_EVENT_TYPES = ("agent.reasoning",)


async def compact_reasoning(session, days: int) -> int:
    """Delete compactable delta events older than `days` in the session's
    tenant scope. Returns the row count removed. `days <= 0` is a no-op."""
    if days <= 0:
        return 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    res = await session.execute(
        delete(AnalysisEvent).where(
            AnalysisEvent.event_type.in_(COMPACTABLE_EVENT_TYPES),
            AnalysisEvent.created_at < cutoff,
        )
    )
    return res.rowcount
