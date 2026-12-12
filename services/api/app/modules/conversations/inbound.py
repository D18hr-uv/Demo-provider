"""P7-05 inbound reply ingestion (J-03, compendium "Prospect reply handling").

Authenticate (HMAC + 5-minute replay window) → deduplicate by (provider, event_id) → resolve the
conversation through our own references only (reply token, In-Reply-To) — never by matching the
sender's address across tenants → process opt-out/complaint first → record the reply, cancel
conflicting queued agent follow-ups, update the CRM timeline.
"""

import hashlib
import hmac
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from email.utils import parseaddr

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.conversations import suppression
from app.modules.conversations.classify import INTENT_LABEL, classify, strip_quoted
from app.modules.conversations.models import Conversation, Message, WebhookEvent
from app.modules.conversations.service import contact_of
from app.modules.crm import service as crm

PROVIDER = "local-email"
REPLAY_WINDOW_S = 300


def sign(secret: str, timestamp: str, body: bytes) -> str:
    return hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


def _unauthenticated() -> AppError:
    return AppError("WEBHOOK_UNAUTHENTICATED", "Webhook signature is missing or invalid.", 401)


def verify(
    secret: str, timestamp: str | None, signature: str | None, body: bytes, now: datetime
) -> None:
    if not timestamp or not signature:
        raise _unauthenticated()
    try:
        ts = int(timestamp)
    except ValueError as exc:
        raise _unauthenticated() from exc
    if abs(now.timestamp() - ts) > REPLAY_WINDOW_S:
        raise _unauthenticated()
    if not hmac.compare_digest(sign(secret, timestamp, body), signature):
        raise _unauthenticated()


@dataclass(frozen=True)
class InboundEmail:
    event_id: str
    from_address: str
    to_address: str
    subject: str
    text: str
    in_reply_to: str | None = None


@dataclass(frozen=True)
class IngestResult:
    status: str
    conversation_id: uuid.UUID | None = None
    intent: str | None = None
    message_id: uuid.UUID | None = None


def _norm(addr: str) -> str:
    """The bare address: "Jane <JANE@x.com>" → "jane@x.com"."""
    return (parseaddr(addr)[1] or addr).strip().lower()


def _ref(value: str | None) -> str | None:
    if not value:
        return None
    return f"<{value.strip().strip('<>')}>"


def _by_token(db: Session, to_address: str) -> Conversation | None:
    domain = re.escape(get_settings().reply_domain)
    m = re.fullmatch(rf"reply\+([A-Za-z0-9_-]+)@{domain}", _norm(to_address))
    if m is None:
        return None
    return db.scalar(select(Conversation).where(Conversation.reply_token == m.group(1)))


def _by_reference(db: Session, in_reply_to: str | None) -> Conversation | None:
    ref = _ref(in_reply_to)
    if ref is None:
        return None
    conv_ids = set(
        db.scalars(
            select(Message.conversation_id).where(
                Message.direction == "out", Message.provider_ref == ref
            )
        )
    )
    if len(conv_ids) != 1:
        return None
    return db.get(Conversation, conv_ids.pop())


def _resolve(db: Session, event: InboundEmail) -> tuple[Conversation | None, str]:
    """Resolve through our own references only. Never by the sender's address."""
    by_token, by_ref = _by_token(db, event.to_address), _by_reference(db, event.in_reply_to)
    if by_token is not None and by_ref is not None and by_token.id != by_ref.id:
        return None, "AMBIGUOUS_REFERENCE"
    conv = by_token or by_ref
    if conv is None:
        return None, "NO_MATCHING_CONVERSATION"
    if contact_of(db, conv) is None:
        return None, "NO_CONTACT"
    return conv, ""


def ingest_email(db: Session, event: InboundEmail, now: datetime) -> IngestResult:
    inserted = db.execute(
        insert(WebhookEvent)
        .values(
            id=uuid.uuid4(),
            provider=PROVIDER,
            event_id=event.event_id,
            verified=True,
            status="processed",
        )
        .on_conflict_do_nothing(constraint="uq_webhook_events_provider_event")
        .returning(WebhookEvent.id)
    ).scalar()
    if inserted is None:
        return IngestResult("duplicate")
    record = db.get(WebhookEvent, inserted)
    assert record is not None
    conv, reason = _resolve(db, event)
    if conv is None:
        # Manual reconciliation queue: keep only why it failed, nothing about the person.
        record.status, record.detail_json = "unmatched", {"reason": reason}
        return IngestResult("unmatched")
    conv = db.scalar(select(Conversation).where(Conversation.id == conv.id).with_for_update())
    assert conv is not None
    contact = contact_of(db, conv)
    assert contact is not None
    # A reply from another address (alias, colleague) on our own thread reference is still
    # processed: an opt-out is honoured (fail closed); anything else goes to a person.
    other_sender = _norm(contact.email_norm or "") != _norm(event.from_address)
    intent = classify(event.text)
    message = Message(
        tenant_id=conv.tenant_id,
        conversation_id=conv.id,
        direction="in",
        sender_type="contact",
        sender_id=contact.id,
        subject=event.subject[:200] or None,
        body=event.text,
        status="received",
        provider_mode="LOCAL",
        provider_ref=_ref(event.event_id),
        intent=intent,
        sent_at=now,
        delivered_at=now,
    )
    db.add(message)
    conv.last_message_at = now
    if intent in ("opt_out", "complaint"):
        reason_code = "opt_out" if intent == "opt_out" else "complaint"
        suppression.suppress_contact(db, conv.tenant_id, contact, reason_code, "reply")
        conv.status = "closed" if intent == "opt_out" else "needs_human"
        if intent == "complaint":
            conv.handling = "human"
    else:
        conv.status = "needs_human" if intent == "question" or other_sender else "replied"
        # Stop the agent's pending follow-ups to this person (J-03 step 3): queued sends on any
        # of their conversations and email actions still waiting for approval.
        keys = suppression.contact_keys(contact)
        suppression.cancel_outbound(db, conv.tenant_id, "REPLIED", keys=keys, only_agent=True)
        suppression.cancel_email_approvals(db, conv.tenant_id, keys, "Prospect replied.")
    db.flush()
    if conv.lead_id is not None:
        first = strip_quoted(event.text).split("\n", 1)[0][:120]
        crm.record_activity(
            db,
            conv.tenant_id,
            "lead",
            conv.lead_id,
            "message.received",
            None,
            f"Reply received ({INTENT_LABEL[intent]})"
            f"{' from another address' if other_sender else ''}: {first}",
            ref_id=message.id,
            details={
                "conversation_id": str(conv.id),
                "intent": intent,
                "other_sender": other_sender,
            },
            actor_type="contact",
        )
    record.tenant_id, record.conversation_id = conv.tenant_id, conv.id
    record.detail_json = {"intent": intent}
    return IngestResult("processed", conv.id, intent, message.id)
