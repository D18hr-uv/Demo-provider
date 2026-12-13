"""Public (unauthenticated) booking endpoints. Scoped by the booking-link key or invite token."""

from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Header, Query, Request, Response
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    EmailStr,
    StringConstraints,
    field_validator,
)

from app.core import ratelimit
from app.core.envelope import ok
from app.core.errors import AppError
from app.modules.identity.dependencies import DbDep
from app.modules.orchestration import routes as orchestration_routes
from app.modules.scheduling import booking
from app.modules.scheduling.schemas import valid_timezone

router = APIRouter(tags=["public-booking"])
IdemKey = Annotated[str | None, Header(alias="Idempotency-Key", min_length=8, max_length=100)]


class BookIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start_at: AwareDatetime
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    email: EmailStr
    timezone: str

    _tz = field_validator("timezone")(valid_timezone)


class RescheduleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start_at: AwareDatetime


def _client(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.get("/public/book/{key}")
def booking_page(
    key: str,
    db: DbDep,
    request: Request,
    tz: Annotated[str | None, Query(max_length=64)] = None,
) -> dict[str, Any]:
    ratelimit.hit(f"book-page:{key}:{_client(request)}", 60, 60)
    return ok(booking.page(db, key, booking.valid_zone(tz)))


@router.post("/public/book/{key}")
def book(
    key: str,
    body: BookIn,
    db: DbDep,
    request: Request,
    background: BackgroundTasks,
    response: Response,
    idem: IdemKey = None,
) -> dict[str, Any]:
    if not idem:
        raise AppError(
            "IDEMPOTENCY_KEY_REQUIRED", "Send an Idempotency-Key header with each booking.", 422
        )
    ratelimit.hit(f"book:{key}:{_client(request)}", 20, 3600)
    out, created = booking.book(
        db, key, idem, body.start_at, body.name, str(body.email), body.timezone
    )
    response.status_code = 201 if created else 200
    orchestration_routes.kick_worker(request, background)
    return ok(out)


@router.post("/public/demo-invites/{token}/reschedule")
def reschedule(
    token: str, body: RescheduleIn, db: DbDep, request: Request, background: BackgroundTasks
) -> dict[str, Any]:
    ratelimit.hit(f"invite:{token[:12]}", 30, 60)
    out = booking.reschedule(db, token, body.start_at)
    orchestration_routes.kick_worker(request, background)
    return ok(out)


@router.post("/public/demo-invites/{token}/cancel")
def cancel(token: str, db: DbDep, request: Request, background: BackgroundTasks) -> dict[str, Any]:
    ratelimit.hit(f"invite:{token[:12]}", 30, 60)
    out = booking.cancel(db, token)
    orchestration_routes.kick_worker(request, background)
    return ok(out)
