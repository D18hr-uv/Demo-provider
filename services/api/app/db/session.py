"""Database engine and readiness check."""

from collections.abc import Iterator

import structlog
from fastapi import Request
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as OrmSession

from app.core.config import Settings

_log = structlog.get_logger("db")


def get_engine(settings: Settings) -> Engine:
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 2},
    )


def check_database(engine: Engine) -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError as exc:
        _log.warning("db.readiness_failed", exc_type=type(exc).__name__)
        return False


def get_db(request: Request) -> Iterator[OrmSession]:
    """One ORM session per request: commit on success, roll back on any error."""
    session = OrmSession(bind=request.app.state.engine, expire_on_commit=False)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
