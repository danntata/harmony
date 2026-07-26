"""SIH-A: Strategy Ingestion Hub — the one door.

Accepts a strategy as pasted text, a Pine script, or an uploaded file (PDF /
DOCX / MD / TXT / image, base64-encoded), runs it through the ingestion
adapters + concept extractor, and persists an editable `StrategySpec`. The
scanner (SIH-B) consumes these specs.

Binary uploads arrive base64-encoded in JSON to keep one content type across
the API; text/paste/pine skip the encode.
"""

import base64
import binascii
import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from harmony_core.ingestion import (
    MAX_INGEST_BYTES,
    IngestionError,
    get_extractor,
    ingest,
)
from harmony_core.models import StrategyConversation, StrategySpec, utcnow

from ..deps import Auth, TenantSession

router = APIRouter(prefix="/strategy-hub", tags=["strategy-hub"])


class IngestIn(BaseModel):
    # exactly one of `text` (paste/pine/md) or `file_b64` (binary upload)
    text: str | None = Field(default=None, max_length=MAX_INGEST_BYTES)
    file_b64: str | None = Field(default=None)
    filename: str = Field(default="strategy.txt", max_length=200)
    source_kind: str | None = None
    title: str | None = Field(default=None, max_length=120)


def _to_bytes(body: IngestIn) -> bytes:
    if body.file_b64:
        try:
            data = base64.b64decode(body.file_b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(422, f"invalid base64 upload: {exc}") from None
        if len(data) > MAX_INGEST_BYTES:
            raise HTTPException(422, f"file exceeds {MAX_INGEST_BYTES//(1024*1024)} MB")
        return data
    if body.text is not None:
        return body.text.encode()
    raise HTTPException(422, "provide either `text` or `file_b64`")


def _run_ingest(body: IngestIn) -> dict:
    data = _to_bytes(body)
    try:
        return ingest(data, body.filename, body.source_kind)
    except IngestionError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/preview")
async def preview(body: IngestIn, auth: Auth):
    """Parse → concepts + a *draft* spec (extractor run, nothing persisted).
    The user reviews/corrects before saving."""
    out = _run_ingest(body)
    spec = get_extractor().extract(
        out["text"], out["source_kind"], out["concepts"], title=body.title
    )
    return {
        "source_kind": out["source_kind"],
        "text_excerpt": out["text"][:1500],
        "concepts": out["concepts"],
        "warnings": out["warnings"],
        "draft_spec": spec,
    }


def _serialize(s: StrategySpec) -> dict:
    return {
        "id": str(s.id), "title": s.title, "version": s.version,
        "source_kind": s.source_kind, "source_filename": s.source_filename,
        "summary": s.summary, "key_levels": s.key_levels,
        "entry_logic": s.entry_logic, "confirmation": s.confirmation,
        "direction_bias": s.direction_bias,
        "applicable_classes": s.applicable_classes,
        "applicable_sessions": s.applicable_sessions,
        "rr_target": float(s.rr_target) if s.rr_target is not None else None,
        "raw_concepts": s.raw_concepts, "extraction_mode": s.extraction_mode,
        "extraction_confidence": (
            float(s.extraction_confidence) if s.extraction_confidence is not None else None
        ),
        "needs_review": s.needs_review, "created_at": s.created_at.isoformat(),
    }


class SaveIn(IngestIn):
    # optional operator corrections applied over the extracted draft
    overrides: dict = Field(default_factory=dict)


_EDITABLE = {"title", "summary", "key_levels", "entry_logic", "confirmation",
             "direction_bias", "applicable_classes", "applicable_sessions",
             "rr_target", "needs_review"}


@router.post("/specs", status_code=201)
async def save_spec(body: SaveIn, auth: Auth, session: TenantSession):
    """Extract and persist a spec, with any operator corrections applied."""
    out = _run_ingest(body)
    extractor = get_extractor()
    draft = extractor.extract(out["text"], out["source_kind"], out["concepts"],
                              title=body.title)
    for key, value in (body.overrides or {}).items():
        if key in _EDITABLE:
            draft[key] = value

    spec = StrategySpec(
        tenant_id=auth.tenant_id, user_id=auth.user_id,
        title=draft["title"][:120], source_kind=out["source_kind"],
        source_filename=body.filename[:200], summary=draft["summary"],
        key_levels=draft["key_levels"], entry_logic=draft["entry_logic"],
        confirmation=draft["confirmation"], direction_bias=draft["direction_bias"],
        applicable_classes=draft["applicable_classes"],
        applicable_sessions=draft["applicable_sessions"],
        rr_target=draft["rr_target"], raw_concepts=draft["raw_concepts"],
        extraction_mode=extractor.mode,
        extraction_confidence=draft["extraction_confidence"],
        needs_review=draft["needs_review"],
    )
    session.add(spec)
    await session.flush()
    return _serialize(spec)


@router.get("/specs")
async def list_specs(auth: Auth, session: TenantSession, limit: int = 50):
    # a personal library ("your strategies") — owner-scoped on top of tenant RLS
    rows = (
        await session.execute(
            select(StrategySpec).where(StrategySpec.user_id == auth.user_id)
            .order_by(StrategySpec.created_at.desc()).limit(min(limit, 200))
        )
    ).scalars().all()
    return {"items": [_serialize(s) for s in rows]}


@router.get("/specs/{spec_id}")
async def get_spec(spec_id: uuid.UUID, auth: Auth, session: TenantSession):
    spec = await session.get(StrategySpec, spec_id)
    if spec is None or spec.user_id != auth.user_id:
        raise HTTPException(404, "strategy spec not found")
    return _serialize(spec)


class PatchIn(BaseModel):
    overrides: dict = Field(default_factory=dict)


@router.patch("/specs/{spec_id}")
async def edit_spec(spec_id: uuid.UUID, body: PatchIn, auth: Auth,
                    session: TenantSession):
    """Operator correction. Bumps the version and clears needs_review (a human
    has now vetted it)."""
    spec = await session.get(StrategySpec, spec_id)
    if spec is None or spec.user_id != auth.user_id:
        raise HTTPException(404, "strategy spec not found")
    for key, value in (body.overrides or {}).items():
        if key in _EDITABLE:
            setattr(spec, key, value)
    spec.version += 1
    spec.needs_review = bool(body.overrides.get("needs_review", False))
    spec.updated_at = utcnow()
    return _serialize(spec)


@router.delete("/specs/{spec_id}", status_code=204)
async def delete_spec(spec_id: uuid.UUID, auth: Auth, session: TenantSession):
    spec = await session.get(StrategySpec, spec_id)
    if spec is None or spec.user_id != auth.user_id:
        raise HTTPException(404, "strategy spec not found")
    await session.delete(spec)


# ── Strategy Studio: multi-turn refinement ──────────────────────────────
#
# A conversation is an accumulating description of one strategy. Each user
# turn is re-extracted together with everything said before it, so a later
# instruction ("make it H4", "tighten the stop") genuinely overrides an
# earlier one instead of producing a second unrelated spec.


class ConversationIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_INGEST_BYTES)
    title: str | None = Field(default=None, max_length=120)


def _agent_reply(spec: dict) -> str:
    """A plain restatement of what the desk understood. Deliberately factual:
    this is the user's chance to catch a misreading before anything is run."""
    bits: list[str] = []
    # The extractor can emit a taxonomy token here rather than a direction
    # (the stub returns "level_type"), which would read as "level_type bias".
    # Only restate it when it is actually a direction.
    _DIRECTIONS = {"long", "short", "both", "bullish", "bearish", "neutral"}
    bias = str(spec.get("direction_bias") or "").lower()
    if bias in _DIRECTIONS:
        bits.append(f"{bias} bias")
    if spec.get("entry_logic"):
        bits.append(str(spec["entry_logic"]).replace("_", " "))
    classes = spec.get("applicable_classes") or []
    if classes:
        bits.append("on " + ", ".join(map(str, classes)))
    sessions = spec.get("applicable_sessions") or []
    if sessions:
        bits.append("during " + ", ".join(map(str, sessions)))
    if spec.get("rr_target"):
        bits.append(f"targeting {spec['rr_target']}R")
    levels = spec.get("key_levels") or []
    if levels:
        bits.append(f"{len(levels)} key level(s)")
    read = "; ".join(bits) if bits else "no concrete rules yet"
    return f"Read as: {read}. Tell me what to change, or run a backtest."


def _conversation_json(c: StrategyConversation) -> dict:
    return {
        "id": str(c.id),
        "title": c.title,
        "turns": c.turns or [],
        "spec": c.spec or {},
        "spec_id": str(c.spec_id) if c.spec_id else None,
        "created_at": c.created_at.isoformat(),
        "updated_at": c.updated_at.isoformat(),
    }


def _extract_from(text: str, title: str | None) -> dict:
    out = ingest(text.encode(), "conversation.txt", "paste")
    spec = get_extractor().extract(
        out["text"], out["source_kind"], out["concepts"], title=title
    )
    return spec if isinstance(spec, dict) else dict(spec)


@router.get("/conversations")
async def list_conversations(auth: Auth, session: TenantSession, limit: int = 30):
    rows = (
        await session.execute(
            select(StrategyConversation)
            .where(StrategyConversation.user_id == auth.user_id)
            .order_by(StrategyConversation.updated_at.desc())
            .limit(min(limit, 100))
        )
    ).scalars().all()
    return {"items": [_conversation_json(c) for c in rows]}


@router.post("/conversations", status_code=201)
async def start_conversation(body: ConversationIn, auth: Auth, session: TenantSession):
    spec = _extract_from(body.text, body.title)
    now = utcnow().isoformat()
    convo = StrategyConversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        title=body.title or (spec.get("title") or body.text[:60]),
        spec=spec,
        turns=[
            {"role": "user", "body": body.text, "spec": None, "at": now},
            {"role": "agent", "body": _agent_reply(spec), "spec": spec, "at": now},
        ],
    )
    session.add(convo)
    await session.flush()
    return _conversation_json(convo)


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: uuid.UUID, auth: Auth, session: TenantSession
):
    c = await session.get(StrategyConversation, conversation_id)
    if c is None or c.user_id != auth.user_id:
        raise HTTPException(404, "conversation not found")
    return _conversation_json(c)


@router.post("/conversations/{conversation_id}/turns")
async def add_turn(
    conversation_id: uuid.UUID,
    body: ConversationIn,
    auth: Auth,
    session: TenantSession,
):
    """Refine. The whole conversation so far is re-extracted with the new
    instruction appended, so the result reflects the accumulated intent."""
    c = await session.get(StrategyConversation, conversation_id)
    if c is None or c.user_id != auth.user_id:
        raise HTTPException(404, "conversation not found")

    prior = "\n".join(t["body"] for t in (c.turns or []) if t.get("role") == "user")
    spec = _extract_from(f"{prior}\n{body.text}".strip(), c.title)

    now = utcnow().isoformat()
    c.turns = [
        *(c.turns or []),
        {"role": "user", "body": body.text, "spec": None, "at": now},
        {"role": "agent", "body": _agent_reply(spec), "spec": spec, "at": now},
    ]
    c.spec = spec
    c.updated_at = utcnow()
    await session.flush()
    return _conversation_json(c)


@router.post("/conversations/{conversation_id}/save", status_code=201)
async def save_conversation_spec(
    conversation_id: uuid.UUID, auth: Auth, session: TenantSession
):
    """Persist the current draft as a real StrategySpec the scanner can use."""
    c = await session.get(StrategyConversation, conversation_id)
    if c is None or c.user_id != auth.user_id:
        raise HTTPException(404, "conversation not found")
    if not c.spec:
        raise HTTPException(422, "this conversation has produced no spec yet")

    # title / summary / needs_review are set explicitly below; leaving them in
    # the splat would be a duplicate keyword argument.
    explicit = {"title", "summary", "needs_review"}
    fields = {k: v for k, v in c.spec.items() if k in _EDITABLE and k not in explicit}
    spec = StrategySpec(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        title=c.title[:120],
        source_kind="paste",
        summary=str(c.spec.get("summary", ""))[:4000],
        raw_concepts=c.spec.get("raw_concepts") or {},
        extraction_mode=str(c.spec.get("extraction_mode", "stub")),
        extraction_confidence=c.spec.get("extraction_confidence"),
        needs_review=True,
        **fields,
    )
    session.add(spec)
    await session.flush()
    c.spec_id = spec.id
    return _serialize(spec)


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: uuid.UUID, auth: Auth, session: TenantSession
):
    c = await session.get(StrategyConversation, conversation_id)
    if c is None or c.user_id != auth.user_id:
        raise HTTPException(404, "conversation not found")
    await session.delete(c)
