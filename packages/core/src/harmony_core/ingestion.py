"""Strategy Ingestion Hub (SIH-A): one-door adapters + concept extraction.

Every input — PDF / TXT / MD / DOCX, a Pine script, a strategy screenshot, or
pasted text — converges to **normalized text**, which `detect_concepts` mines
for recognized trading concepts and the Extractor turns into a structured
`StrategySpec`. Heavy parsers (pypdf, python-docx, Tesseract) are **lazily
imported** so this module loads anywhere; a missing optional lib/binary
degrades to a clear `IngestionError`, never a crash.

Two honesty rules baked in here, consistent with the rest of the platform:
- **Pine Script is parsed for CONCEPTS, never executed** — it cannot run
  outside TradingView. We read variable names, comments, and Pine idioms.
- **OCR extracts TEXT off an image**, not chart patterns from pixels
  (that is computer vision, explicitly out of scope for v1 — SIH-D).

Extraction has the same stub/real split as the engine: `StubExtractor` is a
deterministic concept recognizer (keyless, golden-tested); `RealExtractor` is
LLM structured-extraction (credits-gated). `get_extractor()` picks by env.
"""

import os
import re

MAX_INGEST_BYTES = 8 * 1024 * 1024
MAX_TEXT_CHARS = 200_000

SOURCE_KINDS = ("pdf", "docx", "text", "markdown", "pine", "image", "paste")


class IngestionError(ValueError):
    """A document could not be read into text. Always user-safe."""


# ── the concept vocabulary (canonical concept → keyword aliases) ─────────
# Lowercased substring match over normalized text. Deliberately generous on
# aliases (traders name things many ways) and deterministic.

LEVEL_CONCEPTS = {
    "previous_day_high": ("previous day high", "prev day high", "pdh",
                          "yesterday's high", "yesterday high", "prev_day_high",
                          "previousdayhigh", "pd high"),
    "previous_day_low": ("previous day low", "prev day low", "pdl",
                         "yesterday's low", "yesterday low", "prev_day_low",
                         "previousdaylow", "pd low"),
    "previous_week_high": ("previous week high", "pwh", "prior week high",
                           "last week high"),
    "previous_week_low": ("previous week low", "pwl", "prior week low",
                          "last week low"),
    "daily_open": ("daily open", "day open", "today's open", "midnight open",
                   "true day open"),
    "weekly_open": ("weekly open", "week open", "weekly_open", "weeklyopen"),
    "monthly_open": ("monthly open", "month open", "monthly_open"),
    "order_block": ("order block", "orderblock", "order-block", " ob ", "bullish ob",
                    "bearish ob"),
    "fair_value_gap": ("fair value gap", "fvg", "imbalance"),
    "liquidity": ("liquidity", "liquidity pool", "liquidity sweep",
                  "buyside liquidity", "sellside liquidity", "buy-side liquidity",
                  "sell-side liquidity", "stop hunt", "stop run"),
    "equal_highs": ("equal highs", "eqh"),
    "equal_lows": ("equal lows", "eql"),
    "support_resistance": ("support", "resistance", "s/r", "key level",
                           "supply zone", "demand zone", "supply", "demand"),
}

SESSION_CONCEPTS = {
    "london": ("london", "london session", "london range", "london open",
               "london killzone"),
    "new_york": ("new york", "ny session", "new york open", "ny open",
                 "new york killzone", "ny killzone"),
    "asia": ("asia", "asian session", "tokyo", "asian range", "asian killzone"),
}

# entry_logic vocabulary (order = priority when several are present)
ENTRY_CONCEPTS = {
    "breakout": ("breakout", "break out", "break of structure", "bos ", "bos.",
                 "breaks above", "breaks below", "break above", "break below"),
    "liquidity_sweep": ("liquidity sweep", "sweep", "stop hunt", "stop run",
                        "turtle soup", "raid"),
    "rejection": ("rejection", "reject", "wick rejection", "pin bar",
                  "rejection candle", "bounce"),
    "retest": ("retest", "re-test", "pullback", "mitigation", "re test"),
}

INDICATOR_CONCEPTS = {
    "ema": ("ema", "exponential moving average"),
    "sma": ("sma", "simple moving average", "moving average"),
    "rsi": ("rsi", "relative strength"),
    "macd": ("macd",),
    "atr": ("atr", "average true range"),
    "vwap": ("vwap",),
    "bollinger": ("bollinger",),
}

CLASS_MENTIONS = {
    "fx": ("forex", " fx ", "currency", "currencies", "eurusd", "gbpusd",
           "usdjpy", "audusd", "usdcad", "major pairs", "fx pairs", "cable"),
    "metal": ("gold", "xauusd", "xau", "silver", "xagusd", "metals", "bullion"),
    "index": ("indices", "index", "nas100", "nasdaq", "us30", "dow", "sp500",
              "spx", "s&p", "es futures", "dax", "ftse", "ger40"),
    "crypto": ("crypto", "bitcoin", "btc", "ethereum", " eth ", "btcusd",
               "altcoin"),
    # NB: no bare "ticker" — it false-matches Pine's `syminfo.tickerid`
    "equity": ("stock", "stocks", "equity", "equities", "shares",
               "stock ticker", "single stock"),
}


def _hits(text: str, aliases: tuple[str, ...], text_nospace: str = "") -> bool:
    """Substring match, with a whitespace-collapsed fallback for MULTI-WORD
    aliases — OCR routinely glues or drops spaces ("previous day high" →
    "previousday high"), so a compound concept must still match its de-spaced
    form. Single-token aliases (e.g. ' fx ') keep their word boundaries."""
    for a in aliases:
        if a in text:
            return True
        stripped = a.strip()
        if text_nospace and " " in stripped and stripped.replace(" ", "") in text_nospace:
            return True
    return False


def detect_concepts(text: str) -> dict:
    """Mine normalized text for recognized trading concepts. Deterministic —
    the same text always yields the same structure."""
    t = f" {text.lower()} "
    tn = re.sub(r"\s+", "", t)  # OCR-damage-tolerant matching for compounds
    levels = [c for c, al in LEVEL_CONCEPTS.items() if _hits(t, al, tn)]
    sessions = [c for c, al in SESSION_CONCEPTS.items() if _hits(t, al, tn)]
    entries = [c for c, al in ENTRY_CONCEPTS.items() if _hits(t, al, tn)]
    indicators = [c for c, al in INDICATOR_CONCEPTS.items() if _hits(t, al, tn)]
    classes = [c for c, al in CLASS_MENTIONS.items() if _hits(t, al, tn)]
    return {
        "levels": levels, "sessions": sessions, "entries": entries,
        "indicators": indicators, "classes": classes,
    }


# Pine idioms: previous-day/-week/-month structural refs the keyword scan alone
# would miss (e.g. request.security(..., "D", high[1])).
_PINE_IDIOMS = [
    (re.compile(r'"D".{0,40}high\[1\]|high\[1\].{0,40}"D"', re.S), "previous_day_high"),
    (re.compile(r'"D".{0,40}low\[1\]|low\[1\].{0,40}"D"', re.S), "previous_day_low"),
    (re.compile(r'"W".{0,30}\bopen\b|\bopen\b.{0,30}"W"', re.S), "weekly_open"),
    (re.compile(r'"M".{0,30}\bopen\b|\bopen\b.{0,30}"M"', re.S), "monthly_open"),
    (re.compile(r'"W".{0,40}high|high.{0,40}"W"', re.S), "previous_week_high"),
    (re.compile(r'"W".{0,40}low|low.{0,40}"W"', re.S), "previous_week_low"),
]


def _pine_concepts(text: str) -> list[str]:
    return [c for rx, c in _PINE_IDIOMS if rx.search(text)]


# ── RR target parsing ────────────────────────────────────────────────────
_RR_PATTERNS = [
    re.compile(r"\b1\s*[:/]\s*(\d+(?:\.\d+)?)\b"),          # 1:3, 1/2.5
    re.compile(r"\b(\d+(?:\.\d+)?)\s*r\b", re.I),            # 3R
    re.compile(r"risk[\s-]*(?:to[\s-]*)?reward(?:\s*of)?\s*(?:1\s*[:/]\s*)?(\d+(?:\.\d+)?)", re.I),
    re.compile(r"\brr\s*(?:of\s*)?(?:1\s*[:/]\s*)?(\d+(?:\.\d+)?)", re.I),
]


def parse_rr(text: str) -> float | None:
    for rx in _RR_PATTERNS:
        m = rx.search(text)
        if m:
            try:
                val = float(m.group(1))
                if 0.5 <= val <= 20:
                    return round(val, 2)
            except ValueError:
                continue
    return None


# ── document adapters (lazy imports; missing dep → IngestionError) ───────


def _decode_text(data: bytes) -> str:
    for enc in ("utf-8", "utf-16", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def _pdf_to_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - image built with the dep
        raise IngestionError("PDF support is not installed on this server") from exc
    import io

    try:
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception as exc:  # noqa: BLE001 — malformed PDF is user error
        raise IngestionError(f"could not read the PDF: {exc}") from None


def _docx_to_text(data: bytes) -> str:
    try:
        import docx  # python-docx
    except ImportError as exc:  # pragma: no cover
        raise IngestionError("DOCX support is not installed on this server") from exc
    import io

    try:
        doc = docx.Document(io.BytesIO(data))
        return "\n".join(p.text for p in doc.paragraphs)
    except Exception as exc:  # noqa: BLE001
        raise IngestionError(f"could not read the DOCX: {exc}") from None


def _image_to_text(data: bytes) -> str:
    """OCR the TEXT on a strategy screenshot. Chart-pattern recognition from
    pixels is out of scope (SIH-D). Needs the Tesseract binary in the image."""
    try:
        import io

        import pytesseract
        from PIL import Image
    except ImportError as exc:  # pragma: no cover
        raise IngestionError("image/OCR support is not installed on this server") from exc
    try:
        text = pytesseract.image_to_string(Image.open(io.BytesIO(data)))
    except Exception as exc:  # noqa: BLE001 — bad image or missing binary
        raise IngestionError(
            f"could not OCR the image (is Tesseract installed?): {exc}"
        ) from None
    if not text.strip():
        raise IngestionError(
            "no readable text found in the image — OCR reads a strategy "
            "write-up, not chart patterns"
        )
    return text


_PINE_MARKERS = ("//@version=", "indicator(", "strategy(", "request.security",
                 "ta.", "plot(", "syminfo.")


def looks_like_pine(text: str) -> bool:
    head = text[:2000].lower()
    return sum(m in head for m in _PINE_MARKERS) >= 2


def sniff_kind(filename: str, declared: str | None) -> str:
    if declared in SOURCE_KINDS:
        return declared
    name = (filename or "").lower()
    if name.endswith(".pdf"):
        return "pdf"
    if name.endswith(".docx"):
        return "docx"
    if name.endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")):
        return "image"
    if name.endswith((".pine", ".ps")):
        return "pine"
    if name.endswith(".md"):
        return "markdown"
    return "text"


def ingest(data: bytes, filename: str = "", source_kind: str | None = None) -> dict:
    """One door: bytes → {source_kind, text, concepts, warnings}. Raises
    IngestionError (user-safe) on unreadable input."""
    if len(data) > MAX_INGEST_BYTES:
        raise IngestionError(f"file exceeds {MAX_INGEST_BYTES // (1024*1024)} MB")
    kind = sniff_kind(filename, source_kind)
    warnings: list[str] = []

    if kind == "pdf":
        text = _pdf_to_text(data)
    elif kind == "docx":
        text = _docx_to_text(data)
    elif kind == "image":
        text = _image_to_text(data)
    else:  # text | markdown | pine | paste
        text = _decode_text(data)
        # a pasted/uploaded Pine script often lacks a .pine name — sniff the
        # content so the idiom booster (below) still runs
        if kind in ("text", "markdown", "paste") and looks_like_pine(text):
            kind = "pine"

    text = text.strip()
    if not text:
        raise IngestionError("no readable text extracted from the input")
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS]
        warnings.append(f"input truncated to {MAX_TEXT_CHARS} characters")

    concepts = detect_concepts(text)
    if kind == "pine":
        for c in _pine_concepts(text):
            if c not in concepts["levels"]:
                concepts["levels"].append(c)
    if not any(concepts.values()):
        warnings.append("no recognized trading concepts found — the extracted "
                        "strategy will be sparse and flagged for review")
    return {"source_kind": kind, "text": text, "concepts": concepts,
            "warnings": warnings}


# ── extraction: text/concepts → structured StrategySpec dict ─────────────

SPEC_FIELDS = ("title", "source_kind", "summary", "key_levels", "entry_logic",
               "confirmation", "direction_bias", "applicable_classes",
               "applicable_sessions", "rr_target", "raw_concepts",
               "extraction_confidence", "needs_review")

_LEVEL_LABELS = {
    "previous_day_high": "previous day high", "previous_day_low": "previous day low",
    "previous_week_high": "previous week high", "previous_week_low": "previous week low",
    "daily_open": "daily open", "weekly_open": "weekly open",
    "monthly_open": "monthly open", "order_block": "order blocks",
    "fair_value_gap": "fair value gaps", "liquidity": "liquidity",
    "equal_highs": "equal highs", "equal_lows": "equal lows",
    "support_resistance": "support/resistance",
}


def _entry_logic(concepts: dict) -> str:
    entries = concepts["entries"]
    if "breakout" in entries and "retest" not in entries:
        return "breakout"
    if "retest" in entries:
        return "retest"
    # A rejection/sweep AT a key level IS level-interaction — the rejection is
    # the confirmation (captured separately), not the entry class. Only call it
    # "rejection" when there is no level context to anchor the entry.
    if concepts["levels"]:
        return "level_interaction"
    if "rejection" in entries or "liquidity_sweep" in entries:
        return "rejection"
    return "discretionary"


def _default_classes(concepts: dict) -> list[str]:
    """Level/session/ICT-style strategies are class-agnostic and used most on
    fx, metal, and index — a sensible default when the doc names no markets."""
    if concepts["classes"]:
        return concepts["classes"]
    if concepts["levels"] or concepts["sessions"]:
        return ["fx", "metal", "index"]
    return []


class StubExtractor:
    """Deterministic concept→spec extractor. Keyless, golden-tested — the
    keyword and idiom recognizers do the work, no LLM."""

    mode = "stub"

    def extract(self, text: str, source_kind: str, concepts: dict | None = None,
                title: str | None = None) -> dict:
        concepts = concepts or detect_concepts(text)
        levels = list(dict.fromkeys(concepts["levels"]))  # de-dupe, keep order
        classes = _default_classes(concepts)
        sessions = concepts["sessions"] or ["any"]
        entry = _entry_logic(concepts)
        confirmation = (
            "breakout" if entry == "breakout"
            else "rejection" if "rejection" in concepts["entries"]
            else "candle_close"
        )
        bias = ("htf_trend" if any(k in text.lower()
                for k in ("higher timeframe", "htf", "trend", "daily bias",
                          "weekly bias")) else "level_type")
        rr = parse_rr(text)

        # summary is a deterministic sentence from the detected structure
        level_str = ", ".join(_LEVEL_LABELS.get(x, x) for x in levels[:5]) or "structural levels"
        summary = (
            f"Level-driven strategy keyed on {level_str}. "
            f"Entry via {entry.replace('_', ' ')}"
            + (f", confirmed by {confirmation.replace('_', ' ')}" if confirmation else "")
            + (f". Sessions: {', '.join(sessions)}" if sessions != ['any'] else "")
            + (f". Target ~{rr}R." if rr else ".")
        )

        populated = sum(bool(v) for v in (levels, classes, sessions, entry != "discretionary",
                                          rr, concepts["entries"]))
        confidence = round(populated / 6, 2)
        needs_review = confidence < 0.5 or entry == "discretionary" or not levels

        return {
            "title": title or "Untitled strategy",
            "source_kind": source_kind,
            "summary": summary,
            "key_levels": levels,
            "entry_logic": entry,
            "confirmation": confirmation,
            "direction_bias": bias,
            "applicable_classes": classes,
            "applicable_sessions": sessions,
            "rr_target": rr,
            "raw_concepts": concepts,
            "extraction_confidence": confidence,
            "needs_review": needs_review,
        }


class RealExtractor:
    """LLM structured extraction (credits-gated). Same output schema as the
    stub. Falls back to the stub and flags `needs_review` when no LLM is
    configured — never fabricates, mirroring the engine's real/stub split."""

    mode = "real"

    def extract(self, text: str, source_kind: str, concepts: dict | None = None,
                title: str | None = None) -> dict:
        if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("OPENAI_API_KEY")):
            spec = StubExtractor().extract(text, source_kind, concepts, title)
            spec["needs_review"] = True
            spec["summary"] = "[structural extraction — LLM unavailable] " + spec["summary"]
            return spec
        # Live LLM extraction is credits-gated (same blocker as the real
        # engine); the prompt/JSON-schema call lands here when credits exist.
        raise NotImplementedError("real LLM extraction pending API credits")


def get_extractor(mode: str | None = None):
    mode = mode or os.environ.get("EXTRACTION_MODE", "stub")
    return RealExtractor() if mode == "real" else StubExtractor()
