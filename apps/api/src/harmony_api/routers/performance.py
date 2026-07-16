"""Agent Performance Analytics (docs/07 module 7) from signal outcomes.

Per-agent accuracy trends + reflection excerpts arrive once Phase 1's
decision-log ingestion unblocks (real engine); until then the module reports
what the data supports: outcome distribution, effectiveness by rating tier,
monthly win-rate trend, and realized alpha vs SPY per closed idea.
"""

from fastapi import APIRouter
from sqlalchemy import case, func, select

from harmony_core.models import PaperPosition, Signal

from ..deps import TenantSession

router = APIRouter(tags=["performance"])


@router.get("/performance")
async def performance(session: TenantSession):
    closed = (
        (await session.execute(
            select(Signal).where(Signal.status != "active")
            .order_by(Signal.closed_at.desc())
        )).scalars().all()
    )

    distribution: dict[str, int] = {}
    by_tier: dict[int, dict] = {}
    monthly: dict[str, dict] = {}
    alpha_values: list[float] = []
    move_values: list[float] = []

    for s in closed:
        if s.outcome:
            distribution[s.outcome] = distribution.get(s.outcome, 0) + 1
        tier = by_tier.setdefault(s.rating, {"n": 0, "wins": 0, "alpha_sum": 0.0, "alpha_n": 0})
        tier["n"] += 1
        tier["wins"] += 1 if s.outcome == "win" else 0
        if s.alpha_vs_spy is not None:
            tier["alpha_sum"] += float(s.alpha_vs_spy)
            tier["alpha_n"] += 1
            alpha_values.append(float(s.alpha_vs_spy))
        if s.realized_move_pct is not None:
            move_values.append(float(s.realized_move_pct))
        if s.closed_at:
            month = s.closed_at.strftime("%Y-%m")
            m = monthly.setdefault(month, {"n": 0, "wins": 0})
            m["n"] += 1
            m["wins"] += 1 if s.outcome == "win" else 0

    active_count = (
        await session.execute(
            select(func.count()).select_from(Signal).where(Signal.status == "active")
        )
    ).scalar_one()

    # VT-B outcome loop: realized paper execution as its own cohort, keyed by
    # (instrument, timeframe) — the evidence base VT-C's track-record gate reads
    paper_rows = (
        await session.execute(
            select(
                PaperPosition.instrument,
                Signal.timeframe,
                func.count().label("trades"),
                func.sum(case((PaperPosition.realized_pnl > 0, 1), else_=0)).label("wins"),
                func.sum(PaperPosition.realized_pnl).label("pnl"),
            )
            .join(Signal, Signal.id == PaperPosition.signal_id, isouter=True)
            .where(PaperPosition.status == "closed")
            .group_by(PaperPosition.instrument, Signal.timeframe)
        )
    ).all()
    paper_cohorts = [
        {
            "execution": "paper",
            "instrument": r.instrument,
            "timeframe": r.timeframe,
            "trades": int(r.trades),
            "win_rate": round(int(r.wins or 0) / int(r.trades), 4) if r.trades else None,
            "realized_pnl": round(float(r.pnl or 0), 2),
            "expectancy": round(float(r.pnl or 0) / int(r.trades), 2) if r.trades else None,
        }
        for r in paper_rows
    ]

    return {
        "closed_total": len(closed),
        "active_total": active_count,
        "paper_cohorts": paper_cohorts,
        "outcome_distribution": distribution,
        "win_rate": (
            round(distribution.get("win", 0) / len(closed) * 100, 1) if closed else None
        ),
        "avg_realized_move_pct": (
            round(sum(move_values) / len(move_values), 2) if move_values else None
        ),
        "avg_alpha_vs_spy": (
            round(sum(alpha_values) / len(alpha_values), 2) if alpha_values else None
        ),
        "by_rating": [
            {
                "rating": rating,
                "n": t["n"],
                "win_rate": round(t["wins"] / t["n"] * 100, 1) if t["n"] else None,
                "avg_alpha": (
                    round(t["alpha_sum"] / t["alpha_n"], 2) if t["alpha_n"] else None
                ),
            }
            for rating, t in sorted(by_tier.items(), reverse=True)
        ],
        "monthly_win_rate": [
            {"month": m, "n": v["n"], "win_rate": round(v["wins"] / v["n"] * 100, 1)}
            for m, v in sorted(monthly.items())
        ],
        "recent_closed": [
            {
                "ticker": s.ticker,
                "direction": s.direction,
                "rating": s.rating,
                "status": s.status,
                "outcome": s.outcome,
                "realized_move_pct": (
                    float(s.realized_move_pct) if s.realized_move_pct is not None else None
                ),
                "alpha_vs_spy": (
                    float(s.alpha_vs_spy) if s.alpha_vs_spy is not None else None
                ),
                "closed_at": s.closed_at.isoformat() if s.closed_at else None,
            }
            for s in closed[:50]
        ],
        # honest placeholder until the real engine's decision log is ingested
        "reflections_pending": True,
    }
