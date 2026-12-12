import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

Channel = Literal["email", "whatsapp", "sms", "linkedin", "voice"]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
Subject = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConversationOpen(_In):
    lead_id: uuid.UUID
    channel: Channel


class ConversationPatch(_In):
    handling: Literal["agent", "human"] | None = None
    status: Literal["open", "closed"] | None = None


class MessageIn(_In):
    subject: Subject | None = None
    body: Body


class SimulateReplyIn(_In):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class ConversationOut(BaseModel):
    id: uuid.UUID
    channel: str
    provider_mode: str
    status: str
    handling: str
    subject: str | None
    lead_id: uuid.UUID | None
    contact_id: uuid.UUID | None
    contact_name: str | None
    recipient: str | None
    suppressed: bool
    business_id: uuid.UUID | None
    visitor_label: str | None
    visitor_email: str | None
    last_message_at: datetime | None
    last_message_preview: str | None
    created_at: datetime


class MessageOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    direction: str
    sender_type: str
    sender_id: uuid.UUID | None
    sender_name: str | None
    run_id: uuid.UUID | None
    subject: str | None
    body: str
    status: str
    provider_mode: str
    provider_ref: str | None
    error_code: str | None
    intent: str | None
    policy: dict[str, Any]
    created_at: datetime
    sent_at: datetime | None
    delivered_at: datetime | None


class PreviewOut(BaseModel):
    channel: str
    provider_mode: str
    to: str | None
    subject: str | None
    text: str
    policy: dict[str, Any]


class DraftOut(BaseModel):
    subject: str | None
    body: str


class InboundEmailIn(_In):
    event_id: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    from_address: Annotated[str, StringConstraints(min_length=3, max_length=320)]
    to_address: Annotated[str, StringConstraints(min_length=3, max_length=320)]
    subject: Annotated[str, StringConstraints(max_length=500)] = ""
    text: Annotated[str, StringConstraints(min_length=1, max_length=20000)]
    in_reply_to: Annotated[str, StringConstraints(max_length=500)] | None = None


class IngestOut(BaseModel):
    status: str
    conversation_id: uuid.UUID | None
    intent: str | None
    message_id: uuid.UUID | None


class SuppressIn(_In):
    lead_id: uuid.UUID
    reason: Literal["opt_out", "objection", "complaint", "manual"] = "manual"


class SuppressionOut(BaseModel):
    id: uuid.UUID
    channel: str
    reason: str
    source: str
    contact_id: uuid.UUID | None
    contact_name: str | None
    created_at: datetime
