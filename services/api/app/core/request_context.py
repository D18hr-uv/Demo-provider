"""Per-request correlation ID (P0-07, NFR-OBS-001)."""

import time
import uuid
from contextvars import ContextVar

import structlog
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = "X-Request-ID"
request_id_var: ContextVar[str] = ContextVar("request_id", default="")

_log = structlog.get_logger("http")


def current_request_id() -> str:
    rid = request_id_var.get()
    if not rid:
        rid = str(uuid.uuid4())
        request_id_var.set(rid)
    return rid


def _accept_inbound(value: str | None) -> str | None:
    """Echo an inbound ID only if it is a well-formed UUID; anything else is replaced."""
    if not value or len(value) > 36:
        return None
    try:
        return str(uuid.UUID(value))
    except ValueError:
        return None


class RequestContextMiddleware:
    """Pure ASGI middleware: sets the request ID, adds the response header, logs completion."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        inbound = None
        for key, val in scope.get("headers", []):
            if key.lower() == b"x-request-id":
                inbound = val.decode("latin-1")
                break
        rid = _accept_inbound(inbound) or str(uuid.uuid4())
        token = request_id_var.set(rid)
        structlog.contextvars.bind_contextvars(request_id=rid)
        started = time.perf_counter()
        status = 500
        started_response = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status, started_response
            if message["type"] == "http.response.start":
                started_response = True
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers[REQUEST_ID_HEADER] = rid
            await send(message)

        try:
            try:
                await self.app(scope, receive, send_wrapper)
            except Exception as exc:
                _log.exception(
                    "request.unhandled_exception", exc_type=type(exc).__name__, request_id=rid
                )
                if started_response:
                    raise
                from app.core.errors import error_response  # local import: avoids a cycle

                response = error_response(500, "INTERNAL_ERROR", "An unexpected error occurred.")
                await response(scope, receive, send_wrapper)
        finally:
            _log.info(
                "request.completed",
                method=scope.get("method"),
                path=scope.get("path"),
                status=status,
                duration_ms=round((time.perf_counter() - started) * 1000, 1),
            )
            structlog.contextvars.unbind_contextvars("request_id")
            request_id_var.reset(token)
