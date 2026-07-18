"""SIH-A: ingestion adapters + deterministic concept extraction.

Keyless — the stub extractor's recognizers do the work. The Pine fixture is
the phase DoD: an ICT key-levels script must yield a populated StrategySpec.
"""

from harmony_core.ingestion import (
    IngestionError,
    StubExtractor,
    detect_concepts,
    get_extractor,
    ingest,
    parse_rr,
)

# A realistic ICT "key levels" Pine script — names PDH/PDL, weekly open, the
# London range, forex/gold/indices, and level-interaction entry.
ICT_PINE = """
//@version=5
indicator("ICT Key Levels + London Range", overlay=true)
// Higher-timeframe institutional levels: previous day high / low, weekly open
pdh = request.security(syminfo.tickerid, "D", high[1])
pdl = request.security(syminfo.tickerid, "D", low[1])
weeklyOpen = request.security(syminfo.tickerid, "W", open)
// London session range (killzone)
inLondon = time(timeframe.period, "0200-0500", "America/New_York")
// Entry: wait for price to interact with a key level and reject.
// Best markets: Forex majors (EURUSD, GBPUSD), Gold (XAUUSD), Indices (NAS100).
// Bias from the daily trend. Risk-to-reward target 1:3.
longSignal = ta.crossover(close, pdl) and inLondon
plot(pdh, "PDH", color=color.red)
plot(pdl, "PDL", color=color.green)
plot(weeklyOpen, "Weekly Open", color=color.blue)
"""


def test_ingest_pine_extracts_concepts():
    out = ingest(ICT_PINE.encode(), "ict-levels.pine")
    assert out["source_kind"] == "pine"
    levels = out["concepts"]["levels"]
    assert {"previous_day_high", "previous_day_low", "weekly_open"} <= set(levels)
    assert "london" in out["concepts"]["sessions"]
    assert {"fx", "metal", "index"} <= set(out["concepts"]["classes"])


def test_stub_extractor_populates_spec_from_pine():
    """The phase DoD, exactly."""
    out = ingest(ICT_PINE.encode(), "ict-levels.pine")
    spec = StubExtractor().extract(out["text"], out["source_kind"],
                                   out["concepts"], title="ICT Key Levels")
    assert {"previous_day_high", "previous_day_low", "weekly_open"} <= set(spec["key_levels"])
    assert {"fx", "metal", "index"} <= set(spec["applicable_classes"])
    assert spec["entry_logic"] == "level_interaction"
    assert "london" in spec["applicable_sessions"]
    assert spec["rr_target"] == 3.0
    assert spec["direction_bias"] == "htf_trend"
    assert spec["extraction_confidence"] >= 0.5
    assert spec["needs_review"] is False
    assert set(spec).issuperset({
        "title", "summary", "key_levels", "entry_logic", "confirmation",
        "applicable_classes", "applicable_sessions", "rr_target",
    })


def test_breakout_strategy_classified_distinctly():
    text = ("Breakout system: enter on a break of structure above the previous "
            "week high on NAS100 and US30 indices. 2R target.")
    spec = StubExtractor().extract(text, "paste")
    assert spec["entry_logic"] == "breakout"
    assert "index" in spec["applicable_classes"]
    assert spec["rr_target"] == 2.0


def test_rr_parsing_variants():
    assert parse_rr("risk reward of 1:3") == 3.0
    assert parse_rr("target 2.5R") == 2.5
    assert parse_rr("RR 4") == 4.0
    assert parse_rr("no numbers here") is None
    assert parse_rr("1:99") is None  # out of sane range


def test_sparse_input_flags_needs_review():
    spec = StubExtractor().extract("I like to buy low and sell high.", "paste")
    assert spec["needs_review"] is True
    assert spec["entry_logic"] == "discretionary"


def test_markdown_and_text_decode():
    md = b"# My Strategy\n\nBuy at **previous day low** with rejection. Forex only."
    out = ingest(md, "strat.md")
    assert out["source_kind"] == "markdown"
    assert "previous_day_low" in out["concepts"]["levels"]
    assert "fx" in out["concepts"]["classes"]


def test_empty_and_oversized_inputs_raise_cleanly():
    try:
        ingest(b"   ", "empty.txt")
        raise AssertionError("empty input should raise")
    except IngestionError:
        pass
    try:
        ingest(b"x" * (9 * 1024 * 1024), "huge.txt")
        raise AssertionError("oversized input should raise")
    except IngestionError:
        pass


def test_pine_tickerid_does_not_falsely_flag_equities():
    # `syminfo.tickerid` must not trip the equity class (it did once)
    out = ingest(ICT_PINE.encode(), "ict.pine")
    assert "equity" not in out["concepts"]["classes"]
    assert {"fx", "metal", "index"} <= set(out["concepts"]["classes"])


def test_pasted_pine_is_content_sniffed():
    # pasted Pine (filename says .txt) still gets idiom-level extraction
    out = ingest(ICT_PINE.encode(), "pasted.txt")
    assert out["source_kind"] == "pine"
    assert "previous_day_high" in out["concepts"]["levels"]


def test_ocr_glued_text_still_matches_compounds():
    # Tesseract routinely drops/glues spaces; compound concepts must survive it
    damaged = "Enteron break above previousday high. Markets Forex Gold Indices"
    concepts = detect_concepts(damaged)
    assert "previous_day_high" in concepts["levels"]
    assert {"fx", "metal", "index"} <= set(concepts["classes"])


def test_get_extractor_defaults_to_stub():
    assert get_extractor().mode == "stub"
    assert get_extractor("real").mode == "real"


def test_real_extractor_falls_back_without_credits(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    spec = get_extractor("real").extract("previous day high rejection, forex", "paste")
    # never fabricates: falls back to structural stub, flags review
    assert spec["needs_review"] is True
    assert "previous_day_high" in spec["key_levels"]
