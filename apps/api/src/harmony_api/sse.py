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
            yield format_sse(row.seq, row.event_type, row.payload)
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
