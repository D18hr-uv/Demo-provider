"""GET /health (liveness) and GET /ready (readiness incl. database). P0-06."""

from typing import Any

from fastapi import APIRouter, Request

from app.core.envelope import ok
from app.core.errors import AppError
from app.db.session import check_database

router = APIRouter(tags=["operations"])


@router.get("/health")
def health() -> dict[str, Any]:
    return ok({"status": "ok"})


@router.get("/ready")
def ready(request: Request) -> dict[str, Any]:
    if not check_database(request.app.state.engine):
        raise AppError(
            "DEPENDENCY_UNAVAILABLE",
            "A required dependency is unavailable.",
            503,
            details=[{"code": "DATABASE_UNAVAILABLE"}],
        )
    return ok({"status": "ready", "checks": {"database": "ok"}})
