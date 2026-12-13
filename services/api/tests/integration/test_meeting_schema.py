"""P9 session room/host/controller columns."""

import pytest
from sqlalchemy import Engine, text


def test_session_has_host_and_controller_columns(clean_db: Engine) -> None:
    with clean_db.connect() as c:
        cols = {
            r[0]
            for r in c.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name='demo_sessions'"
                )
            )
        }
    assert {
        "room_ref",
        "host_state",
        "host_worker_id",
        "host_heartbeat_at",
        "controller",
        "controller_user_id",
        "current_step",
    } <= cols


@pytest.mark.parametrize(
    ("col", "good", "bad"),
    [("host_state", "connected", "dancing"), ("controller", "human", "robot")],
)
def test_host_columns_are_checked(clean_db: Engine, col: str, good: str, bad: str) -> None:
    with clean_db.connect() as c:
        defs = (
            c.execute(
                text(
                    "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                    "WHERE conrelid='demo_sessions'::regclass"
                )
            )
            .scalars()
            .all()
        )
    mine = [d for d in defs if col in d and f"'{good}'" in d]
    assert mine, f"no check constraint on {col}"
    assert not any(f"'{bad}'" in d for d in mine)
