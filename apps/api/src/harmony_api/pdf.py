"""Investment-memo PDF export (fpdf2, pure Python — no system font deps).

Core fonts are latin-1 only, so text is transliterated; an embedded unicode
font is a Phase 14 polish item.
"""

from fpdf import FPDF

DISCLAIMER = (
    "This document is research and analysis produced by an AI system. "
    "It is not investment advice, an offer, or a recommendation to buy or "
    "sell any security."
)

SECTION_TITLES = {
    "fundamentals": "Fundamental Analysis",
    "technical": "Technical Analysis",
    "news": "News Analysis",
    "sentiment": "Sentiment Analysis",
}

ACTION_LABEL = {
    "strong_buy": "STRONG BUY", "buy": "BUY", "hold": "HOLD",
    "sell": "SELL", "strong_sell": "STRONG SELL",
}


def _latin(text: str) -> str:
    replacements = {"—": "--", "–": "-", "‘": "'", "’": "'",
                    "“": '"', "”": '"', "•": "*", "…": "..."}
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    return text.encode("latin-1", "replace").decode("latin-1")


def render_report_pdf(brand_name: str, report: dict) -> bytes:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    # Brand header (tenant-config driven)
    pdf.set_font("helvetica", "B", 16)
    pdf.set_text_color(22, 40, 63)
    pdf.cell(0, 9, _latin(brand_name), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 10)
    pdf.set_text_color(110, 120, 135)
    pdf.cell(
        0, 6,
        _latin(f"Investment Memo - {report['ticker']} - {report['trade_date']}"),
        new_x="LMARGIN", new_y="NEXT",
    )
    pdf.set_draw_color(176, 138, 62)
    pdf.set_line_width(0.6)
    pdf.line(10, pdf.get_y() + 2, 200, pdf.get_y() + 2)
    pdf.ln(7)

    # Decision box
    decision = report.get("decision") or {}
    pdf.set_font("helvetica", "B", 13)
    pdf.set_text_color(22, 40, 63)
    action = ACTION_LABEL.get(decision.get("action", ""), decision.get("action", "n/a"))
    rating = decision.get("rating")
    line = f"Decision: {action}"
    if rating:
        line += f" ({rating}/5)"
    if decision.get("confidence") is not None:
        line += f" - confidence {round(float(decision['confidence']) * 100)}%"
    pdf.cell(0, 8, _latin(line), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 10)
    pdf.set_text_color(60, 70, 85)
    if decision.get("thesis_summary"):
        pdf.multi_cell(0, 5.5, new_x="LMARGIN", new_y="NEXT", text= _latin(str(decision["thesis_summary"])))
    if decision.get("key_risks"):
        pdf.multi_cell(0, 5.5, new_x="LMARGIN", new_y="NEXT", text= _latin("Key risks: " + " / ".join(decision["key_risks"])))
    if decision.get("horizon"):
        pdf.cell(0, 5.5, _latin(f"Horizon: {decision['horizon']}"),
                 new_x="LMARGIN", new_y="NEXT")
    if decision.get("raw") and not decision.get("thesis_summary"):
        pdf.multi_cell(0, 5.5, new_x="LMARGIN", new_y="NEXT", text= _latin(str(decision["raw"])[:2000]))
    pdf.ln(4)

    # Sections
    sections = report.get("sections") or {}
    for key, title in SECTION_TITLES.items():
        body = sections.get(key)
        if not body:
            continue
        pdf.set_font("helvetica", "B", 12)
        pdf.set_text_color(22, 40, 63)
        pdf.cell(0, 8, _latin(title), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("helvetica", "", 10)
        pdf.set_text_color(60, 70, 85)
        pdf.multi_cell(0, 5.5, new_x="LMARGIN", new_y="NEXT", text= _latin(str(body)[:4000]))
        pdf.ln(2)

    debate = sections.get("debate") or []
    if debate:
        pdf.set_font("helvetica", "B", 12)
        pdf.set_text_color(22, 40, 63)
        pdf.cell(0, 8, "Bull vs Bear Debate", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("helvetica", "", 10)
        pdf.set_text_color(60, 70, 85)
        for rnd in debate:
            pdf.multi_cell(
                0, 5.5, new_x="LMARGIN", new_y="NEXT",
                text=_latin(
                    f"Round {rnd.get('round')}/{rnd.get('of')}: "
                    f"BULL: {rnd.get('bull_summary', '')} | "
                    f"BEAR: {rnd.get('bear_summary', '')}"
                ),
            )
        pdf.ln(2)

    risk = sections.get("risk")
    if risk:
        pdf.set_font("helvetica", "B", 12)
        pdf.set_text_color(22, 40, 63)
        pdf.cell(0, 8, "Risk Assessment", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("helvetica", "", 10)
        pdf.set_text_color(60, 70, 85)
        pdf.multi_cell(
            0, 5.5, new_x="LMARGIN", new_y="NEXT",
            text=_latin(" / ".join(f"{k}: {v}" for k, v in risk.items() if v)),
        )
        pdf.ln(2)

    # Mandatory disclaimer
    pdf.ln(4)
    pdf.set_font("helvetica", "I", 8)
    pdf.set_text_color(130, 140, 155)
    pdf.multi_cell(0, 4.5, new_x="LMARGIN", new_y="NEXT", text= _latin(DISCLAIMER))

    return bytes(pdf.output())


DIAG_LABELS = {
    "disposition_effect": "Holding losers, cutting winners",
    "overtrading": "Re-entering quickly after losses",
    "momentum_chasing": "Late entries",
    "anchoring": "Round-number fixation",
}


def render_shadow_pdf(brand_name: str, journal: dict) -> bytes:
    """Shadow Account report (VT-D). Wellbeing rule carries into print:
    verdicts always ship their evidence, framed as improvable behavior."""
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    pdf.set_font("helvetica", "B", 16)
    pdf.set_text_color(22, 40, 63)
    pdf.cell(0, 9, _latin(brand_name), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 10)
    pdf.set_text_color(110, 120, 135)
    pdf.cell(0, 6, _latin(
        f"Shadow Account Report - {journal.get('filename', 'journal')} - "
        f"{journal.get('row_count', 0)} trades"),
        new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(176, 138, 62)
    pdf.set_line_width(0.6)
    pdf.line(10, pdf.get_y() + 2, 200, pdf.get_y() + 2)
    pdf.ln(7)

    profile = journal.get("profile") or {}
    pdf.set_font("helvetica", "B", 12)
    pdf.set_text_color(22, 40, 63)
    pdf.cell(0, 8, "Trading profile", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 10)
    pdf.set_text_color(60, 70, 85)
    stats = [
        ("Closed trades", profile.get("closed")),
        ("Win rate", f"{profile['win_rate'] * 100:.0f}%" if profile.get("win_rate") is not None else None),
        ("Avg holding (days)", profile.get("avg_holding_days")),
        ("Win/loss ratio", profile.get("pnl_ratio")),
        ("Total P&L", profile.get("pnl_total")),
        ("Max drawdown", profile.get("max_drawdown")),
    ]
    pdf.multi_cell(0, 5.5, new_x="LMARGIN", new_y="NEXT", text=_latin(
        "  |  ".join(f"{k}: {v}" for k, v in stats if v is not None)))
    pdf.ln(3)

    pdf.set_font("helvetica", "B", 12)
    pdf.set_text_color(22, 40, 63)
    pdf.cell(0, 8, "Behavioral patterns (diagnostic, improvable)",
             new_x="LMARGIN", new_y="NEXT")
    for key, diag in (profile.get("diagnostics") or {}).items():
        verdict = ("insufficient data" if diag.get("detected") is None
                   else "pattern found" if diag.get("detected") else "not detected")
        pdf.set_font("helvetica", "B", 10)
        pdf.set_text_color(60, 70, 85)
        pdf.cell(0, 6, _latin(f"{DIAG_LABELS.get(key, key)}: {verdict}"),
                 new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("helvetica", "", 9)
        evidence = "  ".join(
            f"{k.replace('_', ' ')}={v}" for k, v in diag.items()
            if k not in ("detected", "note") and v is not None
        )
        pdf.multi_cell(0, 5, new_x="LMARGIN", new_y="NEXT",
                       text=_latin(f"{diag.get('note', '')}  {evidence}".strip()))
    pdf.ln(3)

    adherence = journal.get("adherence") or {}
    if adherence.get("agreed") is not None:
        pdf.set_font("helvetica", "B", 12)
        pdf.set_text_color(22, 40, 63)
        pdf.cell(0, 8, "Your trades vs the research desk",
                 new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("helvetica", "", 10)
        pdf.set_text_color(60, 70, 85)
        for label, key in (("Traded with a signal", "agreed"),
                           ("Traded against a signal", "overrode"),
                           ("No signal on the book", "off_book")):
            b = adherence.get(key) or {}
            pdf.cell(0, 6, _latin(
                f"{label}: {b.get('trades', 0)} trades, "
                f"realized P&L {b.get('realized_pnl', 0)}"),
                new_x="LMARGIN", new_y="NEXT")
        pdf.cell(0, 6, _latin(
            f"Signals never acted on: {adherence.get('signals_not_acted_on', 0)}"),
            new_x="LMARGIN", new_y="NEXT")

    pdf.ln(4)
    pdf.set_font("helvetica", "I", 8)
    pdf.set_text_color(130, 140, 155)
    pdf.multi_cell(0, 4.5, new_x="LMARGIN", new_y="NEXT", text=_latin(
        DISCLAIMER + " Behavioral diagnostics describe measurable, changeable "
        "patterns; they are not judgments of the person."))

    return bytes(pdf.output())
