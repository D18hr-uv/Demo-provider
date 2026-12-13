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


@router.get("/public/demo-room/state")
def room_state(db: DbDep, request: Request, pt: ParticipantToken = None) -> dict[str, Any]:
    client = request.client.host if request.client else "unknown"
    ratelimit.hit(f"room-state:{client}", 120, 60)
    return ok(rooms.guest_state(db, pt))


@router.get("/public/demo-room/presentation")
def room_presentation(db: DbDep, pt: ParticipantToken = None) -> dict[str, Any]:
    return ok(rooms.presentation(db, pt))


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


@router.get("/public/demo-room/shots/{shot_id}")
def room_shot(
    shot_id: uuid.UUID, db: DbDep, request: Request, pt: ParticipantToken = None
) -> Response:
    client = request.client.host if request.client else "unknown"
    ratelimit.hit(f"room-shot:{client}", 240, 60)
    shot = rooms.shot_for_guest(db, pt, shot_id)
    return Response(
        content=request.app.state.object_store.get(shot.object_key),
        media_type="image/png",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )
