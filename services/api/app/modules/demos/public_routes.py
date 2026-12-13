"""Public demo invite endpoints: scoped by the invite token, rate-limited, no tenant account."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, Header, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints

from app.core import ratelimit
from app.core.envelope import ok
from app.modules.demos import join
from app.modules.identity.dependencies import DbDep
from app.modules.orchestration import routes as orchestration_routes

router = APIRouter(tags=["public-demo"])
ParticipantHeader = Annotated[str | None, Header(alias="X-Participant-Token", max_length=100)]


class JoinIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)
    ]
    email: EmailStr | None = None
    consent: Literal[True]


def _limit(token: str, what: str, per_minute: int) -> None:
    ratelimit.hit(f"demo-{what}:{token[:16]}", per_minute, 60)


@router.get("/public/demo-invites/{token}")
def invite_details(token: str, db: DbDep) -> dict[str, Any]:
    _limit(token, "details", 60)
    return ok(join.details(db, token))


@router.post("/public/demo-invites/{token}/join")
def join_session(
    token: str, body: JoinIn, db: DbDep, response: Response, pt: ParticipantHeader = None
) -> dict[str, Any]:
    _limit(token, "join", 20)
    out, created = join.join(
        db, token, body.display_name, str(body.email) if body.email else None, pt
    )
    response.status_code = 201 if created else 200
    return ok(out)


@router.post("/public/demo-invites/{token}/leave")
def leave_session(token: str, db: DbDep, pt: ParticipantHeader = None) -> dict[str, Any]:
    _limit(token, "leave", 20)
    return ok(join.leave(db, token, pt))


@router.get("/public/demo-lobby")
def lobby(
    db: DbDep, request: Request, background: BackgroundTasks, pt: ParticipantHeader = None
) -> dict[str, Any]:
    ratelimit.hit(f"demo-lobby:{(pt or '')[:16]}", 120, 60)
    out = join.lobby(db, pt)
    orchestration_routes.kick_worker(request, background)  # moves the session along on time
    return ok(out)
