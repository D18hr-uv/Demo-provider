"""Standard error envelope and exception handlers. Never leak internals."""

from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.envelope import meta
from app.core.request_context import REQUEST_ID_HEADER

_log = structlog.get_logger("errors")

_HTTP_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHENTICATED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    429: "RATE_LIMITED",
}


class AppError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or []


def error_response(
    status_code: int, code: str, message: str, details: list[dict[str, Any]] | None = None
) -> JSONResponse:
    m = meta()
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "details": details or []}, "meta": m},
        headers={REQUEST_ID_HEADER: m["request_id"]},
    )


async def _app_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)
    return error_response(exc.status_code, exc.code, exc.message, exc.details)


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    details = [
        {
            "code": str(e.get("type", "invalid")).upper(),
            "field": ".".join(str(p) for p in e.get("loc", ()) if p != "body"),
            "message": e.get("msg", "Invalid value"),
        }
        for e in exc.errors()
    ]
    return error_response(422, "VALIDATION_ERROR", "The request is invalid.", details)


async def _http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code = _HTTP_CODES.get(exc.status_code, "HTTP_ERROR")
    message = "Resource not found." if exc.status_code == 404 else "The request failed."
    return error_response(exc.status_code, code, message)


async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
    _log.exception("request.unhandled_exception", exc_type=type(exc).__name__)
    return error_response(500, "INTERNAL_ERROR", "An unexpected error occurred.")


async def _db_rejected(_: Request, exc: Exception) -> JSONResponse:
    """The database refused the write: a client error, never a 500 (constraints are a backstop)."""
    from sqlalchemy.exc import IntegrityError

    _log.warning("request.db_rejected", exc_type=type(exc).__name__)
    if isinstance(exc, IntegrityError):
        return error_response(409, "CONFLICT", "The change conflicts with existing data.")
    return error_response(
        422, "VALIDATION_ERROR", "The request contains a value that cannot be stored."
    )


def register_error_handlers(app: FastAPI) -> None:
    from sqlalchemy.exc import DataError, IntegrityError

    app.add_exception_handler(IntegrityError, _db_rejected)
    app.add_exception_handler(DataError, _db_rejected)
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(Exception, _unhandled)


def not_found() -> AppError:
    """A fresh 404 per raise (never share exception instances: tracebacks accumulate)."""
    return AppError("NOT_FOUND", "Resource not found.", 404)
