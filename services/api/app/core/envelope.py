"""Standard response envelope: {"data": ..., "meta": {"request_id": ...}}."""

from typing import Any

from app.core.request_context import current_request_id


def meta() -> dict[str, Any]:
    return {"request_id": current_request_id()}


def ok(data: Any) -> dict[str, Any]:
    return {"data": data, "meta": meta()}
