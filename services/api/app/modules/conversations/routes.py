import uuid
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from pydantic import ValidationError
from sqlalchemy import select

from app.core.config import get_settings
from app.core.envelope import ok
from app.core.errors import AppError, not_found
from app.modules.conversations import inbound, service, suppression
from app.modules.conversations.models import Message, SuppressionRecord
from app.modules.conversations.schemas import (
    ConversationOpen,
    ConversationPatch,
    InboundEmailIn,
    IngestOut,
    MessageIn,
    SimulateReplyIn,
    SuppressIn,
    SuppressionOut,
)
from app.modules.crm import service as crm
from app.modules.crm.models import Contact
from app.modules.identity.dependencies import DbDep
from app.modules.orchestration import routes as orchestration_routes
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(tags=["conversations"])
Reader = Annotated[TenantContext, Depends(require_permission("conversation.read"))]
Sender = Annotated[TenantContext, Depends(require_permission("conversation.send"))]
SuppressionReader = Annotated[TenantContext, Depends(require_permission("suppression.read"))]
SuppressionManager = Annotated[TenantContext, Depends(require_permission("suppression.manage"))]


def _conv(db: DbDep, conv: Any) -> dict[str, Any]:
    return ok(service.conversation_out(db, conv).model_dump(mode="json"))


@router.post("/conversations")
def open_conversation(
    body: ConversationOpen, response: Response, ctx: Sender, db: DbDep
) -> dict[str, Any]:
    conv, created = service.open_conversation(db, ctx.tenant_id, body.lead_id, body.channel)
    response.status_code = 201 if created else 200
    return _conv(db, conv)


@router.get("/conversations")
def list_conversations(
    ctx: Reader,
    db: DbDep,
    status: str | None = None,
    channel: str | None = None,
    lead_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    rows = service.list_conversations(db, ctx.tenant_id, status, channel, lead_id)
    return ok([r.model_dump(mode="json") for r in rows])


@router.get("/conversations/{conv_id}")
def get_conversation(conv_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return _conv(db, service.require_conversation(db, ctx.tenant_id, conv_id))


@router.patch("/conversations/{conv_id}")
def patch_conversation(
    conv_id: uuid.UUID, body: ConversationPatch, ctx: Sender, db: DbDep
) -> dict[str, Any]:
    conv = service.set_state(db, ctx.tenant_id, conv_id, body.handling, body.status)
    return _conv(db, conv)


@router.get("/conversations/{conv_id}/messages")
def list_messages(conv_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    rows = service.list_messages(db, ctx.tenant_id, conv_id)
    return ok([m.model_dump(mode="json") for m in rows])


@router.get("/conversations/{conv_id}/draft")
def draft(conv_id: uuid.UUID, ctx: Sender, db: DbDep) -> dict[str, Any]:
    return ok(service.draft(db, ctx.tenant_id, ctx.user_id, conv_id).model_dump(mode="json"))


@router.post("/conversations/{conv_id}/preview")
def preview(conv_id: uuid.UUID, body: MessageIn, ctx: Sender, db: DbDep) -> dict[str, Any]:
    out = service.preview(db, ctx.tenant_id, conv_id, body.subject, body.body)
    return ok(out.model_dump(mode="json"))


@router.post("/conversations/{conv_id}/messages", status_code=201)
def send_message(
    conv_id: uuid.UUID,
    body: MessageIn,
    request: Request,
    background: BackgroundTasks,
    ctx: Sender,
    db: DbDep,
) -> dict[str, Any]:
    conv = service.require_conversation(db, ctx.tenant_id, conv_id, for_update=True)
    message = service.request_send(
        db,
        ctx.tenant_id,
        conv,
        sender_type="human",
        sender_id=ctx.user_id,
        body=body.body,
        subject=body.subject,
    )
    out = service.message_out(db, message)
    orchestration_routes.kick_worker(request, background)
    return ok(out.model_dump(mode="json"))


@router.post("/webhooks/{provider}")
async def provider_webhook(provider: str, request: Request, db: DbDep) -> dict[str, Any]:
    """Verified provider event ingress (unauthenticated: the signature is the credential)."""
    if provider != inbound.PROVIDER:
        raise not_found()
    raw = await request.body()
    inbound.verify(
        get_settings().webhook_secret,
        request.headers.get("X-AISW-Timestamp"),
        request.headers.get("X-AISW-Signature"),
        raw,
        service.utcnow(),
    )
    try:
        payload = InboundEmailIn.model_validate_json(raw)
    except ValidationError as exc:
        raise AppError("VALIDATION_ERROR", "Invalid inbound event.", 422) from exc
    result = inbound.ingest_email(
        db, inbound.InboundEmail(**payload.model_dump()), service.utcnow()
    )
    return ok(IngestOut(**result.__dict__).model_dump(mode="json"))


@router.post("/conversations/{conv_id}/simulate-reply")
def simulate_reply(
    conv_id: uuid.UUID, body: SimulateReplyIn, ctx: Sender, db: DbDep
) -> dict[str, Any]:
    """Prototype-only: a prospect "replies" through the same signed webhook path."""
    settings = get_settings()
    if settings.app_env not in ("local", "test"):
        raise not_found()
    conv = service.require_conversation(db, ctx.tenant_id, conv_id)
    contact = service.contact_of(db, conv)
    last_ref = db.scalar(
        select(Message.provider_ref)
        .where(
            Message.conversation_id == conv.id,
            Message.direction == "out",
            Message.status.in_(("submitted", "delivered")),
        )
        .order_by(Message.sent_at.desc())
        .limit(1)
    )
    if conv.channel != "email" or contact is None or not contact.email_norm or not last_ref:
        raise AppError("NOTHING_SENT", "Send an email first; then the prospect can reply.", 409)
    event = InboundEmailIn(
        event_id=f"sim-{uuid.uuid4()}",
        from_address=contact.email_norm,
        to_address=f"reply+{conv.reply_token}@{settings.reply_domain}",
        subject=f"Re: {conv.subject or ''}".strip(),
        text=body.text,
        in_reply_to=last_ref,
    )
    raw = event.model_dump_json().encode()
    now = service.utcnow()
    ts = str(int(now.timestamp()))
    inbound.verify(
        settings.webhook_secret, ts, inbound.sign(settings.webhook_secret, ts, raw), raw, now
    )
    result = inbound.ingest_email(db, inbound.InboundEmail(**event.model_dump()), now)
    return ok(IngestOut(**result.__dict__).model_dump(mode="json"))


@router.post("/suppression", status_code=201)
def record_opt_out(body: SuppressIn, ctx: SuppressionManager, db: DbDep) -> dict[str, Any]:
    """Record an opt-out/objection for a lead's contact: every channel, effective immediately."""
    lead = crm.require_lead(db, ctx.tenant_id, body.lead_id, for_update=True)
    written = suppression.suppress_contact(
        db, ctx.tenant_id, lead.contact, body.reason, "api", ctx.user_id
    )
    return ok({"records_written": written, "suppressed": True})


@router.get("/suppression")
def list_suppression(ctx: SuppressionReader, db: DbDep) -> dict[str, Any]:
    rows = db.execute(
        select(SuppressionRecord, Contact.full_name)
        .outerjoin(
            Contact,
            (Contact.id == SuppressionRecord.contact_id)
            & (Contact.tenant_id == SuppressionRecord.tenant_id),
        )
        .where(SuppressionRecord.tenant_id == ctx.tenant_id)
        .order_by(SuppressionRecord.created_at.desc())
        .limit(500)
    ).all()
    out = [
        SuppressionOut(
            id=r.id,
            channel=r.channel,
            reason=r.reason,
            source=r.source,
            contact_id=r.contact_id,
            contact_name=name,
            created_at=r.created_at,
        ).model_dump(mode="json")
        for r, name in rows
    ]
    return ok(out)
