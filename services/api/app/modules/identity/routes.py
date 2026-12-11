from typing import Any

from fastapi import APIRouter, Request, Response
from sqlalchemy import select

from app.core.envelope import ok
from app.modules.identity import service
from app.modules.identity.dependencies import SESSION_COOKIE, CurrentUserDep, DbDep
from app.modules.identity.models import User
from app.modules.identity.schemas import LoginIn, MembershipOut, RegisterIn, UserOut
from app.modules.tenants.models import Membership, Tenant

router = APIRouter(tags=["identity"])


def _user_out(user: User) -> dict[str, Any]:
    return UserOut(id=user.id, email=user.email_norm, display_name=user.display_name).model_dump(
        mode="json"
    )


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(service.SESSION_TTL.total_seconds()),
        httponly=True,
        samesite="lax",
        secure=False,  # local prototype over http; production requires Secure
        path="/",
    )


@router.post("/auth/register", status_code=201)
def register(body: RegisterIn, response: Response, db: DbDep) -> dict[str, Any]:
    signed = service.register(db, body.email, body.password, body.display_name)
    _set_cookie(response, signed.token)
    return ok({"user": _user_out(signed.user)})


@router.post("/auth/login")
def login(body: LoginIn, response: Response, db: DbDep) -> dict[str, Any]:
    signed = service.login(db, body.email, body.password)
    _set_cookie(response, signed.token)
    return ok({"user": _user_out(signed.user)})


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: DbDep) -> dict[str, Any]:
    service.logout(db, request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(SESSION_COOKIE, path="/")
    return ok({"signed_out": True})


@router.get("/me")
def me(user: CurrentUserDep, db: DbDep) -> dict[str, Any]:
    rows = db.execute(
        select(Membership.tenant_id, Tenant.name, Membership.role)
        .join(Tenant, Tenant.id == Membership.tenant_id)
        .where(Membership.user_id == user.id, Membership.status == "active")
        .order_by(Tenant.name)
    ).all()
    return ok(
        {
            "user": UserOut(
                id=user.id, email=user.email, display_name=user.display_name
            ).model_dump(mode="json"),
            "memberships": [
                MembershipOut(tenant_id=t, tenant_name=n, role=r).model_dump(mode="json")
                for t, n, r in rows
            ],
        }
    )
