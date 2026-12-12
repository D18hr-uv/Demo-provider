import uuid
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response

from app.core.envelope import ok
from app.modules.conversations import service
from app.modules.conversations.schemas import (
    ConversationOpen,
    ConversationPatch,
    MessageIn,
)
from app.modules.identity.dependencies import DbDep
from app.modules.orchestration import routes as orchestration_routes
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(tags=["conversations"])
Reader = Annotated[TenantContext, Depends(require_permission("conversation.read"))]
Sender = Annotated[TenantContext, Depends(require_permission("conversation.send"))]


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
