"""P7-04 outbound dispatcher (worker contract, compendium §6).

Tx 1 locks the attempt, re-checks cancellation, suppression and (for agent messages) the
emergency stop, then marks it ``submitting``. The provider call happens with no transaction open.
Tx 2 records the result. The Message-ID is derived from the attempt id, so a worker that died
after the provider accepted the message is reconciled by looking the Message-ID up, never by
sending again.
"""

import uuid
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.adapters.channels import (
    AdapterError,
    ChannelAdapter,
    OutboundMessage,
    ProviderResult,
    adapter_for,
    message_id_for,
)
from app.core.config import get_settings
from app.modules.conversations import suppression
from app.modules.conversations.models import CommunicationAttempt, Conversation, Message
from app.modules.conversations.service import (
    CHANNEL_LABEL,
    business_name,
    contact_of,
    utcnow,
)
from app.modules.crm import service as crm
from app.modules.orchestration.controls import is_stopped

AdapterFactory = Callable[[str], ChannelAdapter]
DONE = ("submitted", "failed", "cancelled")


def default_adapter(channel: str) -> ChannelAdapter:
    return adapter_for(channel, get_settings())


def _lock(db: Session, attempt_id: uuid.UUID) -> tuple[CommunicationAttempt, Message] | None:
    att = db.scalar(
        select(CommunicationAttempt).where(CommunicationAttempt.id == attempt_id).with_for_update()
    )
    if att is None:
        return None
    msg = db.scalar(select(Message).where(Message.id == att.message_id).with_for_update())
    assert msg is not None
    return att, msg


def _cancel(att: CommunicationAttempt, msg: Message, code: str) -> str:
    att.status, att.error_code = "cancelled", code
    msg.status, msg.error_code = "cancelled", code
    return "cancelled"


def _blocked_reason(
    db: Session, att: CommunicationAttempt, msg: Message, conv: Conversation
) -> str | None:
    if msg.status == "cancelled":
        return msg.error_code or "CANCELLED"
    contact = contact_of(db, conv)
    keys = [suppression.match_key(att.recipient)]
    if contact is not None:
        keys += suppression.contact_keys(contact)
    if suppression.is_suppressed(db, att.tenant_id, att.channel, keys):
        return "SUPPRESSED"
    if msg.sender_type == "agent":
        if conv.handling == "human" or conv.status == "closed":
            return "TAKEN_OVER"
        if is_stopped(db, att.tenant_id):
            return "KILL_SWITCH"
    return None


def _outbound(db: Session, att: CommunicationAttempt, msg: Message) -> OutboundMessage:
    settings = get_settings()
    conv = db.get(Conversation, msg.conversation_id)
    assert conv is not None
    return OutboundMessage(
        channel=att.channel,
        to=att.recipient,
        subject=msg.subject,
        body=msg.body,
        message_id=message_id_for(att.id, settings.mail_domain),
        from_name=business_name(db, conv),
        reply_to=f"reply+{conv.reply_token}@{settings.reply_domain}",
    )


def dispatch(
    engine: Engine,
    attempt_id: uuid.UUID,
    adapter_factory: AdapterFactory | None = None,
    now: datetime | None = None,
) -> str:
    """Send one queued attempt. Returns the attempt status afterwards.

    An attempt already ``submitting`` has an unknown outcome (a worker died, or the connection
    dropped after the provider may have accepted it). It is reconciled first — before any
    re-check, so a message that did go out is recorded as sent — and it never goes back to
    ``queued``: every retry looks the Message-ID up before sending again.
    """
    factory = adapter_factory or default_adapter
    with Session(engine) as db, db.begin():
        locked = _lock(db, attempt_id)
        if locked is None:
            return "missing"
        att, msg = locked
        if att.status in DONE:
            return att.status
        unknown = att.status == "submitting"
        outbound = _outbound(db, att, msg)
    adapter = factory(outbound.channel)
    if unknown and adapter.find(outbound.message_id):  # AdapterError: stays submitting, retried
        _record(engine, attempt_id, ProviderResult("delivered", outbound.message_id), True, now)
        return "submitted"
    with Session(engine) as db, db.begin():
        locked = _lock(db, attempt_id)
        if locked is None:
            return "missing"
        att, msg = locked
        if att.status in DONE:
            return att.status
        conv = db.get(Conversation, msg.conversation_id)
        assert conv is not None
        reason = _blocked_reason(db, att, msg, conv)
        if reason is not None:
            return _cancel(att, msg, reason)
        att.status, msg.status, att.tries = "submitting", "submitting", att.tries + 1
    try:
        result = adapter.send(outbound)
    except AdapterError:
        _note_error(engine, attempt_id)
        raise
    delivered = result.status == "delivered"
    if result.status == "submitted":
        try:
            delivered = adapter.find(outbound.message_id)
        except AdapterError:
            delivered = False  # sent; delivery stays unconfirmed
    _record(engine, attempt_id, result, delivered, now)
    return "submitted"


def _note_error(engine: Engine, attempt_id: uuid.UUID) -> None:
    """The send may or may not have reached the provider: keep ``submitting`` (outcome unknown)."""
    with Session(engine) as db, db.begin():
        locked = _lock(db, attempt_id)
        if locked is not None and locked[0].status == "submitting":
            locked[0].error_code = "PROVIDER_UNAVAILABLE"


def _record(
    engine: Engine,
    attempt_id: uuid.UUID,
    result: ProviderResult,
    delivered: bool,
    now: datetime | None = None,
) -> None:
    now = now or utcnow()
    with Session(engine) as db, db.begin():
        locked = _lock(db, attempt_id)
        assert locked is not None
        att, msg = locked
        if att.status in DONE:
            return
        att.status, att.provider_ref, att.error_code = "submitted", result.provider_ref, None
        msg.provider_ref, msg.sent_at, msg.error_code = result.provider_ref, now, None
        if result.status == "simulated":
            msg.status = "simulated"
        elif delivered:
            msg.status, msg.delivered_at = "delivered", now
        else:
            msg.status = "submitted"
        conv = db.get(Conversation, msg.conversation_id)
        assert conv is not None
        conv.last_message_at = now
        if conv.lead_id is None:
            return
        label = CHANNEL_LABEL.get(att.channel, att.channel)
        what = msg.subject or msg.body.split("\n", 1)[0][:80]
        if att.provider_mode == "SIMULATED":
            kind, summary = "message.simulated", f"{label} (SIMULATED — not sent): {what}"
        else:
            where = " — Mailpit" if att.channel == "email" else ""
            kind, summary = "message.sent", f"{label} sent ({att.provider_mode}{where}): {what}"
        crm.record_activity(
            db,
            att.tenant_id,
            "lead",
            conv.lead_id,
            kind,
            msg.sender_id,
            summary,
            ref_id=msg.id,
            details={"conversation_id": str(conv.id), "provider_mode": att.provider_mode},
            actor_type="agent" if msg.sender_type == "agent" else None,
        )


def fail_message(engine: Engine, attempt_id: uuid.UUID, code: str) -> None:
    """The worker gave up: record a terminal failure the person can see."""
    with Session(engine) as db, db.begin():
        locked = _lock(db, attempt_id)
        if locked is None:
            return
        att, msg = locked
        if att.status in DONE:
            return
        att.status, att.error_code = "failed", code
        msg.status, msg.error_code = "failed", code
