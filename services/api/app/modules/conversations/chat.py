"""P7-06 website chat (FR-COM-WEBCHAT-001): AI disclosure, privacy notice, handoff, abuse limits,
retention. The assistant answers only from the business's approved knowledge, citing the source,
and abstains otherwise; it never answers once a person has taken over.
"""

import hashlib
import re
import secrets
import uuid
from datetime import datetime, timedelta

from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.modules.businesses.models import BusinessProfile
from app.modules.conversations.models import ChatWidget, Conversation, Message
from app.modules.conversations.service import new_token, utcnow
from app.modules.knowledge import retrieval
from app.modules.orchestration.controls import is_stopped

MAX_TEXT = 1000
MAX_VISITOR_MESSAGES = 30
PER_MINUTE = 6
SESSIONS_PER_HOUR = 200
AI_DISCLOSURE = "You are chatting with an AI assistant, not a person."
PAUSED = "The assistant is paused right now. A person from the team will reply here."
ABSTAIN = (
    "I don't have approved information on that. "
    'Would you like a person to follow up? Use "Talk to a person" below.'
)


def privacy_notice(business_name: str, retention_days: int) -> str:
    return (
        f"{business_name} stores this conversation to answer you and to let a person follow up. "
        f"It is deleted after {retention_days} days without activity. "
        "Do not share passwords or payment details. You can ask for a person at any time."
    )


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# --- staff configuration -------------------------------------------------------------------


def get_widget(db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID) -> ChatWidget | None:
    return db.scalar(
        select(ChatWidget).where(
            ChatWidget.tenant_id == tenant_id, ChatWidget.business_id == business_id
        )
    )


def set_widget(
    db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID, enabled: bool
) -> ChatWidget:
    business = db.scalar(
        select(BusinessProfile).where(
            BusinessProfile.id == business_id, BusinessProfile.tenant_id == tenant_id
        )
    )
    if business is None:
        raise not_found()
    widget = get_widget(db, tenant_id, business_id)
    if widget is None:
        widget = ChatWidget(
            tenant_id=tenant_id, business_id=business_id, widget_key=secrets.token_urlsafe(16)
        )
        db.add(widget)
    widget.enabled = enabled
    db.flush()
    return widget


def widget_out(widget: ChatWidget | None) -> dict[str, object]:
    if widget is None:
        return {"enabled": False, "widget_key": None, "retention_days": 30, "public_path": None}
    return {
        "enabled": widget.enabled,
        "widget_key": widget.widget_key,
        "retention_days": widget.retention_days,
        "public_path": f"/chat/{widget.widget_key}",
    }


# --- public visitor side -------------------------------------------------------------------


def require_live_widget(db: Session, key: str) -> tuple[ChatWidget, str]:
    widget = db.scalar(select(ChatWidget).where(ChatWidget.widget_key == key))
    if widget is None or not widget.enabled:
        raise not_found()
    name = db.scalar(
        select(BusinessProfile.display_name).where(BusinessProfile.id == widget.business_id)
    )
    return widget, name or "This business"


def public_config(db: Session, key: str) -> dict[str, object]:
    widget, name = require_live_widget(db, key)
    return {
        "business_name": name,
        "disclosure": AI_DISCLOSURE,
        "privacy_notice": privacy_notice(name, widget.retention_days),
        "retention_days": widget.retention_days,
    }


def _limited(message: str) -> AppError:
    return AppError("RATE_LIMITED", message, 429)


def _add(
    db: Session, conv: Conversation, direction: str, sender_type: str, body: str, now: datetime
) -> Message:
    m = Message(
        tenant_id=conv.tenant_id,
        conversation_id=conv.id,
        direction=direction,
        sender_type=sender_type,
        body=body,
        status="received" if direction == "in" else "delivered",
        provider_mode="LOCAL",
        sent_at=now,
        delivered_at=now,
    )
    db.add(m)
    conv.last_message_at = now
    db.flush()
    return m


def start_session(db: Session, key: str, now: datetime | None = None) -> tuple[Conversation, str]:
    now = now or utcnow()
    widget, name = require_live_widget(db, key)
    recent = db.scalar(
        select(func.count())
        .select_from(Conversation)
        .where(
            Conversation.tenant_id == widget.tenant_id,
            Conversation.business_id == widget.business_id,
            Conversation.channel == "webchat",
            Conversation.created_at > now - timedelta(hours=1),
        )
    )
    if (recent or 0) >= SESSIONS_PER_HOUR:
        raise _limited("Too many chats right now. Please try again later.")
    token = secrets.token_urlsafe(24)
    conv = Conversation(
        tenant_id=widget.tenant_id,
        business_id=widget.business_id,
        channel="webchat",
        reply_token=new_token(),
        visitor_token_hash=hash_token(token),
        visitor_label=f"Website visitor {token[:4]}",
    )
    db.add(conv)
    db.flush()
    _add(
        db,
        conv,
        "out",
        "agent",
        f"Hi! I'm the {name} assistant. {AI_DISCLOSURE} Ask me about our products and pricing.",
        now,
    )
    return conv, token


def require_session(db: Session, key: str, token: str | None, lock: bool = False) -> Conversation:
    widget, _ = require_live_widget(db, key)
    if not token:
        raise AppError("CHAT_SESSION_INVALID", "This chat session is not valid.", 401)
    stmt = select(Conversation).where(
        Conversation.visitor_token_hash == hash_token(token),
        Conversation.tenant_id == widget.tenant_id,
        Conversation.business_id == widget.business_id,
        Conversation.channel == "webchat",
    )
    if lock:
        stmt = stmt.with_for_update()
    conv = db.scalar(stmt)
    if conv is None:
        raise AppError("CHAT_SESSION_INVALID", "This chat session is not valid.", 401)
    return conv


def visible_messages(db: Session, conv: Conversation) -> list[Message]:
    return list(
        db.scalars(
            select(Message)
            .where(Message.conversation_id == conv.id, Message.tenant_id == conv.tenant_id)
            .order_by(Message.created_at, Message.id)
        )
    )


def _answer(db: Session, conv: Conversation, question: str) -> str:
    assert conv.business_id is not None
    result = retrieval.search(
        db,
        conv.tenant_id,
        question,
        business_ids=[conv.business_id],
        source_ids=None,
        fact_business_ids=[conv.business_id],
    )
    if result.status != "ANSWERED" or not result.evidence:
        return ABSTAIN
    top = result.evidence[0]
    text = " ".join(top.text.split())
    sentences = re.split(r"(?<=[.!?])\s", text)
    best = max(
        sentences,
        key=lambda sent: len(
            set(re.findall(r"\w+", sent.lower())) & set(re.findall(r"\w+", question.lower()))
        ),
    )
    return f"{best.strip()[:400]} (Source: {top.title})"


def visitor_says(
    db: Session, key: str, token: str | None, text: str, now: datetime | None = None
) -> list[Message]:
    now = now or utcnow()
    conv = require_session(db, key, token, lock=True)
    mine = (
        select(func.count())
        .select_from(Message)
        .where(Message.conversation_id == conv.id, Message.sender_type == "visitor")
    )
    if (db.scalar(mine) or 0) >= MAX_VISITOR_MESSAGES:
        raise _limited("This chat has reached its message limit. Ask for a person to follow up.")
    last_minute = db.scalar(mine.where(Message.created_at > now - timedelta(minutes=1)))
    if (last_minute or 0) >= PER_MINUTE:
        raise _limited("You're sending messages too quickly. Please wait a moment.")
    added = [_add(db, conv, "in", "visitor", text, now)]
    if conv.handling == "human":
        conv.status = "needs_human"
        return added
    if is_stopped(db, conv.tenant_id):
        # Emergency stop: the AI assistant does not act; a person picks the chat up.
        conv.handling, conv.status = "human", "needs_human"
        added.append(_add(db, conv, "out", "system", PAUSED, now))
        return added
    added.append(_add(db, conv, "out", "agent", _answer(db, conv, text), now))
    return added


def handoff(
    db: Session, key: str, token: str | None, name: str | None, email: str | None
) -> Conversation:
    conv = require_session(db, key, token, lock=True)
    if conv.handling == "human":
        return conv  # already handed over: repeating it writes nothing
    conv.handling, conv.status = "human", "needs_human"
    if name:
        conv.visitor_label = name
    if email:
        conv.visitor_email = email.strip().lower()
    _add(db, conv, "out", "system", "A person from the team will reply here.", utcnow())
    return conv


def purge_chat(engine: Engine, now: datetime | None = None) -> int:
    """Delete web chats idle longer than their widget's retention period (and their messages)."""
    now = now or utcnow()
    purged = 0
    with Session(engine) as db, db.begin():
        for widget in db.scalars(select(ChatWidget)):
            cutoff = now - timedelta(days=widget.retention_days)
            ids = db.scalars(
                select(Conversation.id).where(
                    Conversation.tenant_id == widget.tenant_id,
                    Conversation.business_id == widget.business_id,
                    Conversation.channel == "webchat",
                    func.coalesce(Conversation.last_message_at, Conversation.created_at) < cutoff,
                )
            ).all()
            if ids:
                db.execute(delete(Conversation).where(Conversation.id.in_(ids)))
                purged += len(ids)
    return purged
