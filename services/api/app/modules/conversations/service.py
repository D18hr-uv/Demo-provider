"""P7-03/04 conversations: open threads, compose, and request governed sends.

A send request evaluates the send policy and, if allowed, writes the message, its communication
attempt and a ``message.send`` task in the caller's transaction (outbox). The dispatcher performs
the external effect later, outside any transaction, after re-checking.
"""

import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.adapters.channels import CHANNEL_MODES
from app.core.errors import AppError, not_found
from app.modules.agents.models import Agent
from app.modules.businesses.models import BusinessProfile
from app.modules.conversations import suppression, templates
from app.modules.conversations.models import CommunicationAttempt, Conversation, Message
from app.modules.conversations.policy import REASON_TEXT, SendInputs, evaluate_send
from app.modules.conversations.schemas import (
    ConversationOut,
    DraftOut,
    MessageOut,
    PreviewOut,
)
from app.modules.crm import service as crm
from app.modules.crm.models import Contact
from app.modules.identity.models import User
from app.modules.orchestration import tasks
from app.modules.orchestration.controls import is_stopped

SEND_TASK = suppression.SEND_TASK
CHANNEL_LABEL = {
    "email": "Email",
    "webchat": "Web chat",
    "whatsapp": "WhatsApp",
    "sms": "SMS",
    "linkedin": "LinkedIn",
    "voice": "Voice call",
}


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_token() -> str:
    return secrets.token_urlsafe(16)


def contact_of(db: Session, conv: Conversation) -> Contact | None:
    if conv.contact_id is None:
        return None
    return db.scalar(
        select(Contact).where(Contact.id == conv.contact_id, Contact.tenant_id == conv.tenant_id)
    )


def address_for(channel: str, contact: Contact | None) -> str | None:
    if contact is None:
        return None
    if channel == "email":
        return contact.email_norm
    if channel in ("sms", "whatsapp", "voice"):
        return contact.phone_e164
    if channel == "linkedin":
        return f"LinkedIn member: {contact.full_name}"
    return None


def business_name(db: Session, conv: Conversation) -> str:
    name = None
    if conv.business_id is not None:
        name = db.scalar(
            select(BusinessProfile.display_name).where(BusinessProfile.id == conv.business_id)
        )
    return name or "AI Sales Workforce"


def require_conversation(
    db: Session, tenant_id: uuid.UUID, conv_id: uuid.UUID, for_update: bool = False
) -> Conversation:
    stmt = select(Conversation).where(
        Conversation.id == conv_id, Conversation.tenant_id == tenant_id
    )
    if for_update:
        stmt = stmt.with_for_update()
    conv = db.scalar(stmt)
    if conv is None:
        raise not_found()
    return conv


def open_conversation(
    db: Session, tenant_id: uuid.UUID, lead_id: uuid.UUID, channel: str
) -> tuple[Conversation, bool]:
    lead = crm.require_lead(db, tenant_id, lead_id)
    existing = db.scalar(
        select(Conversation).where(
            Conversation.tenant_id == tenant_id,
            Conversation.lead_id == lead_id,
            Conversation.channel == channel,
        )
    )
    if existing is not None:
        return existing, False
    conv = Conversation(
        tenant_id=tenant_id,
        lead_id=lead.id,
        contact_id=lead.contact_id,
        business_id=lead.business_id,
        channel=channel,
        reply_token=new_token(),
    )
    db.add(conv)
    db.flush()
    return conv, True


def _suppressed(db: Session, conv: Conversation, contact: Contact | None) -> bool:
    if contact is None:
        return False
    return suppression.is_contact_suppressed(db, conv.tenant_id, contact, conv.channel)


def conversation_out(db: Session, conv: Conversation) -> ConversationOut:
    contact = contact_of(db, conv)
    last = db.scalar(
        select(Message.body)
        .where(Message.conversation_id == conv.id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(1)
    )
    return ConversationOut(
        id=conv.id,
        channel=conv.channel,
        provider_mode=CHANNEL_MODES[conv.channel],
        status=conv.status,
        handling=conv.handling,
        subject=conv.subject,
        lead_id=conv.lead_id,
        contact_id=conv.contact_id,
        contact_name=contact.full_name if contact else None,
        recipient=address_for(conv.channel, contact),
        suppressed=_suppressed(db, conv, contact),
        business_id=conv.business_id,
        visitor_label=conv.visitor_label,
        visitor_email=conv.visitor_email,
        last_message_at=conv.last_message_at,
        last_message_preview=(last[:140] if last else None),
        created_at=conv.created_at,
    )


def list_conversations(
    db: Session,
    tenant_id: uuid.UUID,
    status: str | None = None,
    channel: str | None = None,
    lead_id: uuid.UUID | None = None,
    limit: int = 200,
) -> list[ConversationOut]:
    query = select(Conversation).where(Conversation.tenant_id == tenant_id)
    if status:
        query = query.where(Conversation.status == status)
    if channel:
        query = query.where(Conversation.channel == channel)
    if lead_id:
        query = query.where(Conversation.lead_id == lead_id)
    query = query.order_by(
        func.coalesce(Conversation.last_message_at, Conversation.created_at).desc(),
        Conversation.id,
    ).limit(limit)
    return [conversation_out(db, c) for c in db.scalars(query)]


def message_out(db: Session, m: Message) -> MessageOut:
    sender_name = None
    if m.sender_type == "human" and m.sender_id is not None:
        sender_name = db.scalar(select(User.display_name).where(User.id == m.sender_id))
    elif m.sender_type == "agent" and m.sender_id is not None:
        sender_name = db.scalar(select(Agent.name).where(Agent.id == m.sender_id))
    return MessageOut(
        id=m.id,
        conversation_id=m.conversation_id,
        direction=m.direction,
        sender_type=m.sender_type,
        sender_id=m.sender_id,
        sender_name=sender_name,
        run_id=m.run_id,
        subject=m.subject,
        body=m.body,
        status=m.status,
        provider_mode=m.provider_mode,
        provider_ref=m.provider_ref,
        error_code=m.error_code,
        intent=m.intent,
        policy=dict(m.policy_json or {}),
        created_at=m.created_at,
        sent_at=m.sent_at,
        delivered_at=m.delivered_at,
    )


def list_messages(db: Session, tenant_id: uuid.UUID, conv_id: uuid.UUID) -> list[MessageOut]:
    require_conversation(db, tenant_id, conv_id)
    rows = db.scalars(
        select(Message)
        .where(Message.tenant_id == tenant_id, Message.conversation_id == conv_id)
        .order_by(Message.created_at, Message.id)
    )
    return [message_out(db, m) for m in rows]


def _decide(db: Session, conv: Conversation, sender_type: str) -> tuple[object, str | None]:
    contact = contact_of(db, conv)
    address = address_for(conv.channel, contact)
    decision = evaluate_send(
        SendInputs(
            channel=conv.channel,
            mode=CHANNEL_MODES[conv.channel],
            has_address=bool(address) or conv.channel == "webchat",
            suppressed=_suppressed(db, conv, contact),
            emergency_stop=is_stopped(db, conv.tenant_id),
            sender_type=sender_type,
            taken_over=conv.handling == "human" or conv.status == "closed",
        )
    )
    return decision, address


def _text(db: Session, conv: Conversation, body: str) -> str:
    return templates.finalize(body, business_name(db, conv)) if conv.channel == "email" else body


def draft(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, conv_id: uuid.UUID) -> DraftOut:
    conv = require_conversation(db, tenant_id, conv_id)
    contact = contact_of(db, conv)
    if conv.channel != "email" or contact is None:
        return DraftOut(subject=None, body="")
    sender = db.scalar(select(User.display_name).where(User.id == user_id)) or "The team"
    company = contact.company.name if contact.company else None
    d = templates.draft_email(contact.full_name, sender, business_name(db, conv), company)
    return DraftOut(subject=conv.subject or d.subject, body=d.body)


def preview(
    db: Session, tenant_id: uuid.UUID, conv_id: uuid.UUID, subject: str | None, body: str
) -> PreviewOut:
    conv = require_conversation(db, tenant_id, conv_id)
    decision, address = _decide(db, conv, "human")
    return PreviewOut(
        channel=conv.channel,
        provider_mode=CHANNEL_MODES[conv.channel],
        to=address,
        subject=subject if conv.channel == "email" else None,
        text=_text(db, conv, body),
        policy=decision.as_json(),  # type: ignore[attr-defined]
    )


def blocked(reason_codes: list[str]) -> AppError:
    first = reason_codes[0] if reason_codes else "POLICY_DENIED"
    return AppError(
        "SEND_BLOCKED",
        REASON_TEXT.get(first, "Sending is not allowed by policy."),
        422,
        [{"code": c, "field": "body", "message": REASON_TEXT.get(c, c)} for c in reason_codes],
    )


def request_send(
    db: Session,
    tenant_id: uuid.UUID,
    conv: Conversation,
    *,
    sender_type: str,
    sender_id: uuid.UUID | None,
    body: str,
    subject: str | None = None,
    run_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> Message:
    """Evaluate the send policy; on ALLOW queue the message for the dispatcher (outbox)."""
    now = now or utcnow()
    decision, address = _decide(db, conv, sender_type)
    if decision.outcome != "ALLOW":  # type: ignore[attr-defined]
        raise blocked(decision.reason_codes)  # type: ignore[attr-defined]
    mode = CHANNEL_MODES[conv.channel]
    is_chat = conv.channel == "webchat"
    message = Message(
        tenant_id=tenant_id,
        conversation_id=conv.id,
        direction="out",
        sender_type=sender_type,
        sender_id=sender_id,
        run_id=run_id,
        subject=subject if conv.channel == "email" else None,
        body=_text(db, conv, body),
        status="delivered" if is_chat else "queued",
        provider_mode=mode,
        policy_json=decision.as_json(),  # type: ignore[attr-defined]
        sent_at=now if is_chat else None,
        delivered_at=now if is_chat else None,
    )
    db.add(message)
    db.flush()
    if conv.channel == "email" and subject and not conv.subject:
        conv.subject = subject
    conv.last_message_at = now
    if is_chat:
        return message  # delivered in the database: no external effect
    assert address is not None
    attempt = CommunicationAttempt(
        tenant_id=tenant_id,
        message_id=message.id,
        channel=conv.channel,
        recipient=address,
        provider_mode=mode,
        idempotency_key=f"msg:{message.id}",
    )
    db.add(attempt)
    db.flush()
    tasks.enqueue(db, tenant_id, SEND_TASK, attempt.id, run_after=now)
    return message


def set_state(
    db: Session,
    tenant_id: uuid.UUID,
    conv_id: uuid.UUID,
    handling: str | None,
    status: str | None,
) -> Conversation:
    conv = require_conversation(db, tenant_id, conv_id, for_update=True)
    if handling is not None:
        if handling == "human" and conv.handling != "human":
            suppression.cancel_outbound(
                db, tenant_id, "TAKEN_OVER", conversation_ids=[conv.id], only_agent=True
            )
        conv.handling = handling
        if handling == "agent" and conv.status == "needs_human":
            conv.status = "open"
    if status is not None:
        conv.status = status
    db.flush()
    return conv
