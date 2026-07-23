"""PS-D — saved presets (CRUD, ownership, survives-session) + the alert-match
decision (a stored preset query matching a fresh signal).

The full alert dispatch (worker ctx → notification) is proven by the
preset-alert probe in the PS-D commit; here we lock the deterministic core:
the same grammar that drove the fixture must, from a preset's *stored query
string*, select exactly the matching signal.
"""

import asyncio
import json
import os
import urllib.request
import uuid
from datetime import datetime, timezone

import pytest

if not os.environ.get("HARMONY_INTEGRATION"):
    pytest.skip("integration test — needs API + Postgres", allow_module_level=True)

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from harmony_core.filters import build_signal_filters
from harmony_core.models import Analysis, Signal, SignalValidation

API = os.environ.get("HARMONY_API_URL", "http://localhost:8000")
DB = os.environ.get(
    "MIGRATIONS_DATABASE_URL",
    "postgresql+asyncpg://harmony:harmony_dev@localhost:5432/harmony",
)


def _req(method, path, token=None, body=None):
    req = urllib.request.Request(
        f"{API}{path}",
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {token}"} if token else {})},
        method=method,
    )
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def _fresh_user():
    email = f"preset-{uuid.uuid4().hex[:8]}@harmonycapital.dev"
    return _req("POST", "/v1/auth/register", body={"email": email, "password": "pw123456"})[1]["access_token"]


def test_preset_crud_ownership_and_persistence():
    a = _fresh_user()
    # create
    code, p = _req("POST", "/v1/presets", a,
                   {"name": "H4 FX longs", "query": "?timeframe=4h&direction=buy",
                    "pinned": False, "alert": False})
    assert code == 201, p
    pid = p["id"]
    assert p["query"] == "timeframe=4h&direction=buy"  # leading ? stripped

    # list — the preset is server-persisted (not client state), so it's there
    code, lst = _req("GET", "/v1/presets", a)
    assert code == 200 and any(x["id"] == pid for x in lst["items"])

    # pin + alert toggles
    code, up = _req("PATCH", f"/v1/presets/{pid}", a, {"pinned": True, "alert": True})
    assert code == 200 and up["pinned"] and up["alert"]

    # a different user cannot see or mutate it
    b = _fresh_user()
    _, blst = _req("GET", "/v1/presets", b)
    assert all(x["id"] != pid for x in blst["items"])
    code, _ = _req("PATCH", f"/v1/presets/{pid}", b, {"name": "hijack"})
    assert code == 404
    code, _ = _req("DELETE", f"/v1/presets/{pid}", b)
    assert code == 404

    # owner deletes
    code, _ = _req("DELETE", f"/v1/presets/{pid}", a)
    assert code == 204
    _, lst2 = _req("GET", "/v1/presets", a)
    assert all(x["id"] != pid for x in lst2["items"])


async def _match_from_stored_query():
    engine = create_async_engine(DB)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    tenant = uuid.uuid4()
    now = datetime(2026, 7, 22, 14, 0, tzinfo=timezone.utc)
    async with Session() as session:
        trans = await session.begin()
        try:
            # the preset's stored query (persisting the FilterPreset row needs a
            # real user FK; the match logic only depends on this string)
            stored_query = "timeframe=4h&asset_class=fx&direction=buy&conviction_gte=0.7"
            # a matching signal + validation, and two non-matching ones
            match_id = None
            for label, tf, direction, conv in (
                ("match", "4h", "buy", 0.85), ("no_dir", "4h", "sell", 0.85),
                ("no_conv", "4h", "buy", 0.50),
            ):
                a = Analysis(id=uuid.uuid4(), tenant_id=tenant, ticker="EURUSD",
                             asset_class="fx", trade_date=now.date(), timeframe=tf,
                             status="completed")
                session.add(a)
                await session.flush()
                s = Signal(id=uuid.uuid4(), tenant_id=tenant, analysis_id=a.id,
                           ticker="EURUSD", asset_class="fx", direction=direction,
                           timeframe=tf, rating=5, confidence=0.8, status="active",
                           created_at=now)
                session.add(s)
                await session.flush()
                session.add(SignalValidation(id=uuid.uuid4(), tenant_id=tenant,
                            signal_id=s.id, status="complete", conviction_score=conv))
                if label == "match":
                    match_id = s.id
            await session.flush()

            # the alert decision: does the preset's stored query select the row?
            b = build_signal_filters(dict(x.split("=") for x in stored_query.split("&")))
            assert b.join_validation is True
            q = select(Signal.id).where(Signal.tenant_id == tenant)
            q = q.join(SignalValidation, SignalValidation.signal_id == Signal.id)
            q = q.where(and_(*b.conditions))
            got = {r for r in (await session.execute(q)).scalars()}
            assert got == {match_id}, f"stored-query match selected {got}"
        finally:
            await trans.rollback()
    await engine.dispose()


def test_stored_preset_query_matches_exactly_the_right_signal():
    asyncio.run(_match_from_stored_query())
