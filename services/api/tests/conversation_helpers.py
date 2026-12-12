"""Shared P7 helpers: queue an outbound message directly, read rows back."""

import uuid
from typing import Any

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.adapters.channels import CHANNEL_MODES
from app.modules.conversations.models import CommunicationAttempt, Conversation, Message
from app.modules.orchestration import tasks
from app.modules.orchestration.models import Task


def queue_message(
    engine: Engine,
    s: dict[str, Any],
    channel: str = "email",
    sender_type: str = "human",
    to: str | None = None,
) -> dict[str, uuid.UUID]:
    tid = uuid.UUID(s["tenant"]["id"])
    lead_id = uuid.UUID(s["lead"]["id"])
    with Session(engine) as db, db.begin():
        conv = db.scalar(
            select(Conversation).where(
                Conversation.lead_id == lead_id, Conversation.channel == channel
            )
        )
        if conv is None:
            conv = Conversation(
                tenant_id=tid,
                lead_id=lead_id,
                contact_id=uuid.UUID(s["lead"]["contact"]["id"]),
                channel=channel,
                reply_token=uuid.uuid4().hex,
            )
            db.add(conv)
            db.flush()
        msg = Message(
            tenant_id=tid,
            conversation_id=conv.id,
            direction="out",
            sender_type=sender_type,
            subject="Hello",
            body="Body",
            status="queued",
            provider_mode=CHANNEL_MODES[channel],
        )
        db.add(msg)
        db.flush()
        att = CommunicationAttempt(
            tenant_id=tid,
            message_id=msg.id,
            channel=channel,
            recipient=to or s["lead"]["contact"]["email"],
            provider_mode=CHANNEL_MODES[channel],
            idempotency_key=f"msg:{msg.id}",
        )
        db.add(att)
        db.flush()
        task = tasks.enqueue(db, tid, "message.send", att.id)
        return {"conversation": conv.id, "message": msg.id, "attempt": att.id, "task": task.id}


def row(engine: Engine, model: Any, id_: uuid.UUID) -> Any:
    with Session(engine) as db:
        obj = db.get(model, id_)
        assert obj is not None
        db.expunge(obj)
        return obj


__all__ = ["queue_message", "row", "Task"]
