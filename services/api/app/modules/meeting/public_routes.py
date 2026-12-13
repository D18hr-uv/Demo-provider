"""Public room endpoints, scoped by the participant token from joining the lobby."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Header, Request, Response

from app.core import ratelimit
from app.core.envelope import ok
from app.modules.identity.dependencies import DbDep
from app.modules.meeting import rooms

router = APIRouter(tags=["public-meeting"])
ParticipantToken = Annotated[str | None, Header(alias="X-Participant-Token", max_length=200)]


@router.post("/public/demo-room/token")
def room_token(db: DbDep, request: Request, pt: ParticipantToken = None) -> dict[str, Any]:
    client = request.client.host if request.client else "unknown"
    ratelimit.hit(f"room-token:{client}", 30, 60)
    return ok(rooms.guest_token(db, pt))


@router.get("/public/demo-room/assets/{asset_id}")
def room_asset(
    asset_id: uuid.UUID, db: DbDep, request: Request, pt: ParticipantToken = None
) -> Response:
    asset = rooms.asset_for_guest(db, pt, asset_id)
    return Response(
        content=request.app.state.object_store.get(asset.object_key),
        media_type=asset.media_type,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )
