"""PS-D task 4 — preset alerts: notify when a new signal matches a saved,
alert-enabled filter preset. Deep-links to the exact filtered view.

Evaluated at two points (signal creation and validation-complete) so presets
that reference VT thresholds (conviction/win-rate — unknown until validation
lands) still fire. A Redis dedup guard keyed on (preset, signal) means each
preset alerts at most once per signal, whenever it first matches.
"""

import uuid
from urllib.parse import parse_qsl

from sqlalchemy import and_, select

from harmony_core.filters import build_signal_filters
from harmony_core.models import FilterPreset, Signal, SignalValidation

from .notify import dispatch

_DEDUP_TTL = 7 * 24 * 3600  # a week; a signal's alert window is far shorter


def _flat_params(query: str) -> dict[str, str]:
    """URL query string → flat {key: value} (last value wins), the shape
    build_signal_filters expects."""
    return {k: v for k, v in parse_qsl(query.lstrip("?"), keep_blank_values=False)}


async def evaluate_preset_alerts(ctx, tenant_id, signal_id) -> int:
    """Fire alerts for every alert-preset in the tenant that this signal now
    matches (and hasn't already alerted). Returns the number fired."""
    tid = uuid.UUID(str(tenant_id))
    sid = uuid.UUID(str(signal_id))
    redis = ctx["redis"]

    # gather matches under the tenant session, then dispatch outside it so we
    # don't nest sessions (dispatch opens its own)
    to_fire: list[tuple[uuid.UUID, str, str, str, str]] = []  # user, name, query, ticker, direction
    async with _session_for(ctx, tid) as session:
        presets = (await session.execute(
            select(FilterPreset).where(
                FilterPreset.alert.is_(True), FilterPreset.entity == "signals"
            )
        )).scalars().all()
        if not presets:
            return 0
        signal = await session.get(Signal, sid)
        if signal is None:
            return 0
        for p in presets:
            b = build_signal_filters(_flat_params(p.query))
            q = select(Signal.id).where(Signal.id == sid)
            if b.join_validation:
                q = q.join(SignalValidation, SignalValidation.signal_id == Signal.id)
            if b.conditions:
                q = q.where(and_(*b.conditions))
            matched = (await session.execute(q)).scalar_one_or_none()
            if matched is None:
                continue
            # dedup: SET NX — only the first matcher wins the (preset, signal) key
            first = await redis.set(f"alerted:{p.id}:{sid}", "1", nx=True, ex=_DEDUP_TTL)
            if not first:
                continue
            to_fire.append((p.user_id, p.name, p.query, signal.ticker, signal.direction))

    for user_id, name, query, ticker, direction in to_fire:
        await dispatch(
            ctx, _session_for, tid, user_id,
            "preset_match",
            f"New match: {name}",
            f"{ticker} {direction} matched your saved filter “{name}”.",
            {"path": f"/ideas?status=all&{query.lstrip('?')}", "preset": name},
        )
    return len(to_fire)


def _session_for(ctx, tenant_id):
    # imported lazily to reuse the worker's tenant-scoped session factory
    from .main import _tenant_session

    return _tenant_session(ctx, tenant_id)
