"""SSE stream with Postgres-backed replay + Redis live tail (docs/03 §3.3).

Order of operations matters: subscribe to Redis *before* the DB replay so no
event falls in the gap; duplicates are dropped by seq. The replay session sets
the tenant GUC itself — analysis_events is under forced RLS.
"""

import json

from sqlalchemy import select, text

from harmony_core.db import TERMINAL_EVENTS, channel_for
from harmony_core.models import AnalysisEvent

HEARTBEAT_SECONDS = 15


def format_sse(seq: int, event: str, data: dict) -> str:
    return f"id: {seq}\nevent: {event}\ndata: {json.dumps(data, default=str)}\n\n"


async def event_stream(app, tenant_id, analysis_id, last_event_id: int):
    pubsub = app.state.redis.pubsub()
    await pubsub.subscribe(channel_for(analysis_id))
    try:
        seen = last_event_id

        async with app.state.db() as session:
            await session.execute(
                text("SELECT set_config('app.tenant_id', :tid, true)"),
                {"tid": str(tenant_id)},
            )
            rows = (
                (
                    await session.execute(
                        select(AnalysisEvent)
                        .where(
                            AnalysisEvent.analysis_id == analysis_id,
                            AnalysisEvent.seq > seen,
                        )
                        .order_by(AnalysisEvent.seq)
                    )
                )
                .scalars()
                .all()
            )

        for row in rows:
            seen = row.seq
            # `_at` is added on replay so the reasoning chain can show when each
            # step actually happened rather than when the browser received it —
            # the two differ by the whole run length on a replayed stream.
            # Additive: consumers that ignore it are unaffected. Live events
            # published through Redis are received as they happen, so the
            # client falls back to arrival time for those.
            payload = dict(row.payload or {})
            payload.setdefault("_at", row.created_at.isoformat())
            yield format_sse(row.seq, row.event_type, payload)
            if row.event_type in TERMINAL_EVENTS:
                return

        while True:
            msg = await pubsub.get_message(
                ignore_subscribe_messages=True, timeout=HEARTBEAT_SECONDS
            )
            if msg is None:
                yield ": ping\n\n"  # keep proxies from reaping the stream
                continue
            payload = json.loads(msg["data"])
            if payload["seq"] <= seen:
                continue
            seen = payload["seq"]
            yield format_sse(payload["seq"], payload["event"], payload["data"])
            if payload["event"] in TERMINAL_EVENTS:
                return
    finally:
        await pubsub.unsubscribe()
        await pubsub.aclose()
