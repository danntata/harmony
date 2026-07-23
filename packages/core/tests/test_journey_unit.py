"""PS-E: the Signal Journey composition — pure unit tests (no DB).

Asserts the six stages are always present and correctly ordered, and that
stage statuses reflect the underlying rows across the lifecycle.
"""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace as NS

from harmony_core.journey import STAGES, compose_stages, current_stage

NOW = datetime(2026, 7, 22, 14, 0, tzinfo=timezone.utc)


def _signal(**kw):
    base = dict(
        id=uuid.uuid4(), analysis_id=uuid.uuid4(), ticker="XAUUSD",
        asset_class="metal", timeframe="4h", direction="buy", rating=5,
        confidence=0.8, status="active", operator_status=None, outcome=None,
        realized_move_pct=None, alpha_vs_spy=None, closed_at=None,
    )
    base.update(kw)
    return NS(**base)


def test_stages_are_always_the_six_in_order():
    s = _signal()
    stages = compose_stages(s, None, None, None, [], [], [])
    assert [st["key"] for st in stages] == list(STAGES)


def test_fresh_signal_sits_at_generation_or_validation():
    s = _signal()
    analysis = NS(status="completed", completed_at=NOW, scan_id=None)
    report = NS(decision={"action": "buy", "rating": 5})
    stages = compose_stages(s, analysis, report, None, [], [], [])
    gen = stages[0]
    assert gen["status"] == "done"
    assert stages[1]["status"] == "pending"  # validation not yet run
    assert current_stage(stages) == "validation"


def test_contested_signal_is_held_at_the_gate():
    s = _signal(operator_status="needs_review")
    analysis = NS(status="completed", completed_at=NOW, scan_id=None)
    report = NS(decision={"action": "buy", "rating": 5})
    validation = NS(status="validated", completed_at=NOW, conviction_score=0.6,
                    conviction_components={"harmony_confidence": 0.9, "vt_empirical": 0.4},
                    win_rate=0.6, expectancy=0.3, max_drawdown_pct=-8)
    stages = compose_stages(s, analysis, report, validation, [], [], [])
    gate = next(st for st in stages if st["key"] == "gate")
    assert gate["status"] == "held"
    assert gate["summary"]["contested"] is True
    assert current_stage(stages) == "gate"


def test_watch_signal_skips_validation_gate_execution():
    s = _signal(direction="watch")
    analysis = NS(status="completed", completed_at=NOW, scan_id=None)
    report = NS(decision={"action": "hold", "rating": 3})
    stages = compose_stages(s, analysis, report, None, [], [], [])
    by = {st["key"]: st["status"] for st in stages}
    assert by["validation"] == "skipped"
    assert by["gate"] == "skipped"


def test_fully_executed_winning_signal_settles_in_outcome():
    s = _signal(operator_status="approve", status="stopped", outcome="win",
                realized_move_pct=2.4, closed_at=NOW)
    analysis = NS(status="completed", completed_at=NOW, scan_id=None)
    report = NS(decision={"action": "buy", "rating": 5})
    validation = NS(status="validated", completed_at=NOW, conviction_score=0.82,
                    conviction_components={}, win_rate=0.6, expectancy=0.4,
                    max_drawdown_pct=-6)
    order = NS(id=uuid.uuid4(), status="filled", units=1000, fill_price=2400.5,
               created_at=NOW, idempotency_key="auto-x")
    stages = compose_stages(s, analysis, report, validation, [order], [], [])
    by = {st["key"]: st["status"] for st in stages}
    assert by["operator"] == "done"
    assert by["execution"] == "done"
    assert by["outcome"] == "done"
    assert current_stage(stages) == "outcome"
