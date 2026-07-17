"""VT-D Shadow Account: journal upload → behavior diagnostics → Harmony
adherence comparison.

Journals are PII: user-scoped on top of tenant RLS (another member of the
same workspace cannot read them), consent is an explicit field, and DELETE
removes the upload + trades (account deletion cascades the same way).

Wellbeing framing is part of the contract: diagnostics come back as
detected/not-detected WITH evidence and improvement notes — never a score,
never a nudge toward more trading.
"""

import uuid
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from harmony_core.models import (
    JournalTrade,
    JournalUpload,
    Notification,
    Signal,
    TenantSettings,
    utcnow,
)
from harmony_core.shadow import (
    adherence_comparison,
    build_profile,
    detect_columns,
    parse_journal,
)

from ..deps import Auth, TenantSession

router = APIRouter(prefix="/shadow", tags=["shadow"])

MAX_CSV_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000


class PreviewIn(BaseModel):
    csv_text: str = Field(max_length=MAX_CSV_BYTES)


@router.post("/journals/preview")
async def preview_journal(body: PreviewIn, auth: Auth):
    """Column-mapping preview: detected fields + parsed sample + warnings.
    Nothing is persisted."""
    header = body.csv_text.split("\n", 1)[0].split(",")
    trades, warnings = parse_journal(body.csv_text)
    return {
        "detected_mapping": detect_columns(header),
        "rows_parsed": len(trades),
        "warnings": warnings[:20],
        "sample": [
            {**t, "entry_time": t["entry_time"].isoformat(),
             "exit_time": t["exit_time"].isoformat() if t["exit_time"] else None}
            for t in trades[:5]
        ],
    }


class UploadIn(BaseModel):
    csv_text: str = Field(max_length=MAX_CSV_BYTES)
    filename: str = Field(max_length=200, default="journal.csv")
    consent: bool = False


@router.post("/journals", status_code=201)
async def upload_journal(body: UploadIn, auth: Auth, session: TenantSession):
    if not body.consent:
        raise HTTPException(
            422,
            "explicit consent required: the journal is analyzed for behavioral "
            "patterns and stored until you delete it",
        )
    trades, warnings = parse_journal(body.csv_text)
    if not trades:
        raise HTTPException(422, f"no parseable trades: {'; '.join(warnings[:3])}")
    if len(trades) > MAX_ROWS:
        raise HTTPException(422, f"journal exceeds {MAX_ROWS} trades")

    profile = build_profile(trades)

    # Harmony adherence: signals active over the journal's window
    start = min(t["entry_time"] for t in trades) - timedelta(days=30)
    end = max(t["entry_time"] for t in trades)
    signals = (
        await session.execute(
            select(Signal).where(Signal.created_at >= start,
                                 Signal.created_at <= end)
        )
    ).scalars().all()
    adherence = adherence_comparison(
        trades,
        [{"ticker": s.ticker, "direction": s.direction,
          "created_at": s.created_at, "expires_at": s.expires_at}
         for s in signals],
    )

    upload = JournalUpload(
        tenant_id=auth.tenant_id, user_id=auth.user_id,
        filename=body.filename, consent_at=utcnow(),
        row_count=len(trades), warnings=warnings[:50],
        profile=profile, adherence=adherence,
    )
    session.add(upload)
    await session.flush()
    for t in trades:
        session.add(JournalTrade(
            tenant_id=auth.tenant_id, upload_id=upload.id,
            instrument=t["instrument"], direction=t["direction"],
            units=t["units"], entry_price=t["entry_price"],
            exit_price=t["exit_price"], entry_time=t["entry_time"],
            exit_time=t["exit_time"], pnl=t["pnl"],
        ))
    session.add(Notification(
        tenant_id=auth.tenant_id, user_id=auth.user_id,
        notif_type="analysis_complete",  # default-on channel; digest is opt-in
        title="Shadow Account analysis ready",
        body=f"{body.filename}: {len(trades)} trades analyzed — behavioral "
             "diagnostics and Harmony comparison are ready.",
        data={"path": "/shadow"},
    ))
    return _serialize(upload)


def _serialize(u: JournalUpload) -> dict:
    return {
        "id": str(u.id), "filename": u.filename,
        "row_count": u.row_count, "status": u.status,
        "warnings": u.warnings, "profile": u.profile,
        "adherence": u.adherence,
        "created_at": u.created_at.isoformat(),
    }


@router.get("/journals")
async def list_journals(auth: Auth, session: TenantSession):
    rows = (
        await session.execute(
            select(JournalUpload)
            .where(JournalUpload.user_id == auth.user_id)  # PII: owner only
            .order_by(JournalUpload.created_at.desc()).limit(50)
        )
    ).scalars().all()
    return {"items": [
        {"id": str(u.id), "filename": u.filename, "row_count": u.row_count,
         "created_at": u.created_at.isoformat()} for u in rows
    ]}


@router.get("/journals/{upload_id}")
async def get_journal(upload_id: uuid.UUID, auth: Auth, session: TenantSession):
    u = await session.get(JournalUpload, upload_id)
    if u is None or u.user_id != auth.user_id:  # owner only, 404 either way
        raise HTTPException(404, "journal not found")
    return _serialize(u)


@router.get("/journals/{upload_id}/report.pdf")
async def export_shadow_pdf(upload_id: uuid.UUID, auth: Auth, session: TenantSession):
    """Tenant-branded PDF of the shadow report (owner only)."""
    from ..pdf import render_shadow_pdf

    u = await session.get(JournalUpload, upload_id)
    if u is None or u.user_id != auth.user_id:
        raise HTTPException(404, "journal not found")
    settings = await session.get(TenantSettings, auth.tenant_id)
    brand = settings.brand_name if settings else "Harmony Capital"
    pdf_bytes = render_shadow_pdf(brand, _serialize(u))
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition":
                f'attachment; filename="shadow-{u.filename[:40]}.pdf"'
        },
    )


@router.delete("/journals/{upload_id}", status_code=204)
async def delete_journal(upload_id: uuid.UUID, auth: Auth, session: TenantSession):
    """GDPR: removes the upload and (FK cascade) every stored trade."""
    u = await session.get(JournalUpload, upload_id)
    if u is None or u.user_id != auth.user_id:
        raise HTTPException(404, "journal not found")
    await session.delete(u)
