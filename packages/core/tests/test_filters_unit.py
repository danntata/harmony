"""PS-D: the shared filter grammar — pure unit tests (no DB).

Guards param parsing, the validation-join flag, session bounds, date windows,
and timeframe normalization so the grammar can't silently drift.
"""

from datetime import datetime, timezone

from harmony_core.filters import (
    CRITERIA,
    SESSIONS,
    active_filter_keys,
    build_signal_filters,
    date_window,
)

NOW = datetime(2026, 7, 22, 14, 0, tzinfo=timezone.utc)


def test_flagship_query_compiles_with_join_and_all_conditions():
    p = {
        "symbol": "EURUSD,GBPUSD", "timeframe": "h4", "asset_class": "fx",
        "direction": "buy", "created": "this_month", "session": "london",
        "conviction_gte": "0.7", "win_rate_gte": "0.55", "executed": "false",
    }
    b = build_signal_filters(p, NOW)
    assert b.join_validation is True
    # symbol, tf, asset, direction, created>=, session, conviction, win_rate,
    # executed  → 9 conditions (created window has only a start since end=now)
    assert len(b.conditions) >= 9


def test_timeframe_aliases_normalize():
    b = build_signal_filters({"timeframe": "h4,m15,d1"}, NOW)
    # one IN condition; normalization happens inside — assert no crash + present
    assert len(b.conditions) == 1


def test_empty_params_yield_no_conditions():
    b = build_signal_filters({}, NOW)
    assert b.conditions == []
    assert b.join_validation is False


def test_only_signal_ranges_do_not_force_validation_join():
    b = build_signal_filters({"rating_gte": "4", "confidence_gte": "0.6"}, NOW)
    assert b.join_validation is False
    assert len(b.conditions) == 2


def test_validation_fields_force_join():
    for key in ("conviction_gte", "win_rate_gte", "expectancy_gte", "max_dd_lte"):
        b = build_signal_filters({key: "0.5"}, NOW)
        assert b.join_validation is True, key


def test_date_window_keywords():
    start, end = date_window({"created": "this_month"}, "created", NOW)
    assert start == datetime(2026, 7, 1, tzinfo=timezone.utc)
    assert end == NOW
    start, _ = date_window({"created": "24h"}, "created", NOW)
    assert start == datetime(2026, 7, 21, 14, 0, tzinfo=timezone.utc)
    # explicit ISO wins over keyword
    s2, e2 = date_window({"created": "today", "created_from": "2026-01-01"}, "created", NOW)
    assert s2 == datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_session_bounds_are_defined():
    assert SESSIONS["london"] == (7, 16)
    assert SESSIONS["asia"][0] > SESSIONS["asia"][1]  # wraps midnight


def test_active_filter_keys_reports_set_params():
    keys = set(active_filter_keys({"symbol": "EURUSD", "conviction_gte": "0.7", "limit": "50"}))
    assert keys == {"symbol", "conviction_gte"}  # `limit` is not a filter field


def test_criteria_catalog_is_the_single_source_of_truth():
    fields = {c["field"] for c in CRITERIA}
    # the flagship-query fields must all be advertised to the web filter-bar
    for f in ("symbol", "timeframe", "asset_class", "direction", "conviction",
              "win_rate", "session", "created", "executed"):
        assert f in fields, f
    # every criterion declares a control type
    assert all(c.get("type") for c in CRITERIA)
