import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class IcpOut(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    version: int
    status: str
    rules: dict[str, Any]
    created_by: uuid.UUID | None
    created_at: datetime
