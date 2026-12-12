import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints

from app.core.envelope import ok
from app.modules.conversations import chat
from app.modules.conversations.models import Message
from app.modules.identity.dependencies import DbDep
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(tags=["webchat"])
BusinessReader = Annotated[TenantContext, Depends(require_permission("business.read"))]
Configurer = Annotated[TenantContext, Depends(require_permission("chat.configure"))]
SessionHeader = Annotated[str | None, Header(alias="X-Chat-Session")]


class WidgetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


class VisitorText(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=chat.MAX_TEXT)
    ]


class HandoffIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None
    email: EmailStr | None = None


def _visitor_view(m: Message) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "direction": m.direction,
        "sender_type": m.sender_type,
        "body": m.body,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


@router.get("/businesses/{business_id}/chat-widget")
def get_widget(business_id: uuid.UUID, ctx: BusinessReader, db: DbDep) -> dict[str, Any]:
    return ok(chat.widget_out(chat.get_widget(db, ctx.tenant_id, business_id)))


@router.put("/businesses/{business_id}/chat-widget")
def put_widget(
    business_id: uuid.UUID, body: WidgetIn, ctx: Configurer, db: DbDep
) -> dict[str, Any]:
    return ok(chat.widget_out(chat.set_widget(db, ctx.tenant_id, business_id, body.enabled)))


@router.get("/public/chat/{key}")
def public_config(key: str, db: DbDep) -> dict[str, Any]:
    return ok(chat.public_config(db, key))


@router.post("/public/chat/{key}/sessions", status_code=201)
def start_session(key: str, db: DbDep) -> dict[str, Any]:
    conv, token = chat.start_session(db, key)
    return ok({"session_token": token, "conversation_id": str(conv.id)})


@router.get("/public/chat/{key}/messages")
def messages(key: str, db: DbDep, x_chat_session: SessionHeader = None) -> dict[str, Any]:
    conv = chat.require_session(db, key, x_chat_session)
    return ok(
        {
            "handling": conv.handling,
            "messages": [_visitor_view(m) for m in chat.visible_messages(db, conv)],
        }
    )


@router.post("/public/chat/{key}/messages", status_code=201)
def say(
    key: str, body: VisitorText, db: DbDep, x_chat_session: SessionHeader = None
) -> dict[str, Any]:
    added = chat.visitor_says(db, key, x_chat_session, body.text)
    return ok([_visitor_view(m) for m in added])


@router.post("/public/chat/{key}/handoff")
def handoff(
    key: str, body: HandoffIn, response: Response, db: DbDep, x_chat_session: SessionHeader = None
) -> dict[str, Any]:
    conv = chat.handoff(db, key, x_chat_session, body.name, body.email)
    return ok({"handling": conv.handling, "status": conv.status})
