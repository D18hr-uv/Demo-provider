"""Suppression match keys: normalised, hashed, never the raw address."""

from app.modules.conversations.suppression import match_key


def test_match_key_normalises_case_and_space() -> None:
    assert match_key(" Aarav@Example.COM ") == match_key("aarav@example.com")
    assert "aarav" not in match_key("aarav@example.com")
    assert len(match_key("x")) == 64
