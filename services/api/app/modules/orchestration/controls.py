"""Run controls and the tenant emergency stop (P6-06)."""

import uuid

from sqlalchemy.orm import Session


def is_stopped(db: Session, tenant_id: uuid.UUID) -> bool:
    return False
