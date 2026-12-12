"""P7-03 email draft and the fixed opt-out footer."""

from app.modules.conversations.templates import draft_email, finalize


def test_draft_has_greeting_and_signoff() -> None:
    d = draft_email("Aarav Mehta", "Priya", "Northstar Flow", "Kestrel Logistics")
    assert d.body.startswith("Hi Aarav,\n\n")
    assert d.body.rstrip().endswith("Priya, Northstar Flow")
    assert d.subject == "Northstar Flow for Kestrel Logistics"


def test_finalize_appends_opt_out_footer_once() -> None:
    text = finalize("Hello", "Northstar Flow")
    assert text.startswith("Hello\n\n--\n")
    assert "Reply STOP to opt out" in text
    assert "Northstar Flow" in text
    assert finalize(text, "Northstar Flow") == text
