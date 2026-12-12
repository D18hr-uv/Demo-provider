"""P7-07 suppression (J-05): write the opt-out atomically, then cancel everything queued.

Only a sha256 match key of each address is stored ("minimal data needed to prevent re-contact").
A record's channel is a single channel or ``all``. Senders re-check before every send, so a
send that slipped past cancellation is still stopped (dispatcher and policy).
"""

import hashlib
import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.modules.conversations.models import (
    CommunicationAttempt,
    Conversation,
    Message,
    SuppressionRecord,
)
from app.modules.crm import service as crm
from app.modules.crm.models import Contact, Lead
from app.modules.orchestration import tasks
from app.modules.orchestration.models import AgentRun, ApprovalRequest

SEND_TASK = "message.send"
EMAIL_TOOLS = ("email.send",)


def match_key(address: str) -> str:
    return hashlib.sha256(address.strip().lower().encode()).hexdigest()


def contact_keys(contact: Contact) -> list[str]:
    keys = [match_key(a) for a in (contact.email_norm, contact.phone_e164) if a]
    return [*keys, match_key(f"contact:{contact.id}")]


def is_suppressed(db: Session, tenant_id: uuid.UUID, channel: str, keys: Iterable[str]) -> bool:
    keys = list(keys)
    if not keys:
        return False
    return (
        db.scalar(
            select(SuppressionRecord.id)
            .where(
                SuppressionRecord.tenant_id == tenant_id,
                SuppressionRecord.subject_match_key.in_(keys),
                SuppressionRecord.channel.in_((channel, "all")),
            )
            .limit(1)
        )
        is not None
    )


def is_contact_suppressed(
    db: Session, tenant_id: uuid.UUID, contact: Contact, channel: str = "email"
) -> bool:
    return is_suppressed(db, tenant_id, channel, contact_keys(contact))


def _write(
    db: Session,
    tenant_id: uuid.UUID,
    keys: list[str],
    channel: str,
    reason: str,
    source: str,
    contact_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
) -> int:
    written = 0
    for key in keys:
        result = db.execute(
            insert(SuppressionRecord)
            .values(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                subject_match_key=key,
                channel=channel,
                reason=reason,
                source=source,
                contact_id=contact_id,
                actor_user_id=actor_user_id,
            )
            .on_conflict_do_nothing(constraint="uq_suppression_key_channel")
            .returning(SuppressionRecord.id)
        )
        written += len(result.all())
    return written


def cancel_outbound(
    db: Session,
    tenant_id: uuid.UUID,
    reason: str,
    *,
    keys: list[str] | None = None,
    conversation_ids: list[uuid.UUID] | None = None,
    only_agent: bool = False,
    channels: list[str] | None = None,
) -> int:
    """Cancel queued (not yet claimed) outbound messages, their attempts and send tasks."""
    query = (
        select(CommunicationAttempt, Message)
        .join(Message, Message.id == CommunicationAttempt.message_id)
        .where(
            CommunicationAttempt.tenant_id == tenant_id,
            CommunicationAttempt.status == "queued",
        )
        .with_for_update(of=CommunicationAttempt)
    )
    if conversation_ids is not None:
        query = query.where(Message.conversation_id.in_(conversation_ids))
    if channels is not None:
        query = query.where(CommunicationAttempt.channel.in_(channels))
    if only_agent:
        query = query.where(Message.sender_type == "agent")
    cancelled = 0
    for attempt, message in db.execute(query).all():
        if keys is not None and match_key(attempt.recipient) not in keys:
            continue
        attempt.status, attempt.error_code = "cancelled", reason
        message.status, message.error_code = "cancelled", reason
        tasks.cancel_for(db, tenant_id, SEND_TASK, attempt.id)
        cancelled += 1
    return cancelled


def cancel_email_approvals(
    db: Session, tenant_id: uuid.UUID, keys: list[str], reason: str = "Recipient opted out."
) -> int:
    from app.modules.orchestration.approvals import now
    from app.modules.orchestration.service import RUN_TASK

    pending = db.execute(
        select(ApprovalRequest.id, ApprovalRequest.run_id, ApprovalRequest.payload_json).where(
            ApprovalRequest.tenant_id == tenant_id,
            ApprovalRequest.status == "pending",
            ApprovalRequest.tool_name.in_(EMAIL_TOOLS),
        )
    ).all()
    cancelled = 0
    for approval_id, run_id, payload in pending:
        to = str((payload.get("input") or {}).get("to") or "")
        if not to or match_key(to) not in keys:
            continue
        # Lock order run → approval, as everywhere else in orchestration.
        run = db.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
        a = db.scalar(
            select(ApprovalRequest).where(ApprovalRequest.id == approval_id).with_for_update()
        )
        if run is None or a is None or a.status != "pending":
            continue
        a.status, a.decided_at, a.reason = "cancelled", now(), reason
        cancelled += 1
        if run.status == "waiting_approval":
            run.status = "queued"
            tasks.enqueue(db, tenant_id, RUN_TASK, run.id)
    return cancelled


def suppress_contact(
    db: Session,
    tenant_id: uuid.UUID,
    contact: Contact,
    reason: str,
    source: str,
    actor_user_id: uuid.UUID | None = None,
) -> int:
    """Suppress every address of a contact on every channel. Returns records newly written."""
    keys = contact_keys(contact)
    written = _write(db, tenant_id, keys, "all", reason, source, contact.id, actor_user_id)
    cancel_outbound(db, tenant_id, "SUPPRESSED", keys=keys)
    cancel_email_approvals(db, tenant_id, keys)
    if written:
        lead_ids = db.scalars(
            select(Lead.id).where(Lead.tenant_id == tenant_id, Lead.contact_id == contact.id)
        ).all()
        label = reason.replace("_", " ")
        for lead_id in lead_ids:
            crm.record_activity(
                db,
                tenant_id,
                "lead",
                lead_id,
                "contact.opted_out",
                actor_user_id,
                f"Contact opted out ({label}); all outreach stopped.",
                details={"reason": reason, "source": source},
            )
    return written


def suppress_address(
    db: Session,
    tenant_id: uuid.UUID,
    address: str,
    channel: str,
    reason: str,
    source: str,
    actor_user_id: uuid.UUID | None = None,
) -> int:
    keys = [match_key(address)]
    written = _write(db, tenant_id, keys, channel, reason, source, None, actor_user_id)
    cancel_outbound(
        db, tenant_id, "SUPPRESSED", keys=keys, channels=None if channel == "all" else [channel]
    )
    if channel in ("all", "email"):
        cancel_email_approvals(db, tenant_id, keys)
    return written


def conversations_for_contact(
    db: Session, tenant_id: uuid.UUID, contact_id: uuid.UUID
) -> list[uuid.UUID]:
    return list(
        db.scalars(
            select(Conversation.id).where(
                Conversation.tenant_id == tenant_id, Conversation.contact_id == contact_id
            )
        )
    )
