"""P8-07 session state machine: only the spec's transitions are allowed."""

import pytest

from app.modules.demos.lifecycle import ALLOWED, can_transition


@pytest.mark.parametrize(
    ("frm", "to"),
    [
        ("scheduled", "preparing"),
        ("preparing", "waiting"),
        ("waiting", "live"),
        ("live", "completed"),
        ("live", "degraded"),
        ("degraded", "live"),
        ("degraded", "failed"),
        ("scheduled", "cancelled"),
        ("waiting", "no_show"),
    ],
)
def test_allowed(frm: str, to: str) -> None:
    assert can_transition(frm, to)


@pytest.mark.parametrize(
    ("frm", "to"),
    [
        ("completed", "live"),
        ("cancelled", "scheduled"),
        ("scheduled", "live"),
        ("no_show", "waiting"),
        ("live", "cancelled"),
        ("failed", "live"),
    ],
)
def test_forbidden(frm: str, to: str) -> None:
    assert not can_transition(frm, to)


def test_terminal_states_have_no_exit() -> None:
    for state in ("completed", "cancelled", "no_show", "failed"):
        assert ALLOWED.get(state, frozenset()) == frozenset()
