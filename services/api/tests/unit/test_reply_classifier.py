"""P7-05 rule-based reply classification (opt-out and complaint are checked first)."""

import pytest

from app.modules.conversations.classify import classify, strip_quoted


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("STOP", "opt_out"),
        ("Please unsubscribe me", "opt_out"),
        ("opt-out please", "opt_out"),
        ("Remove me from your list", "opt_out"),
        ("Do not contact me again", "opt_out"),
        ("This is spam, I will report you", "complaint"),
        ("Not interested, thanks", "negative"),
        ("How much does it cost?", "question"),
        ("Sounds good, tell me more", "positive"),
        ("Thanks", "other"),
    ],
)
def test_classify(text: str, intent: str) -> None:
    assert classify(text) == intent


def test_quoted_footer_is_not_an_opt_out() -> None:
    reply = (
        "Sounds good, tell me more\n\nOn Mon, Northstar wrote:\n> Hi Aarav\n"
        "> Reply STOP to opt out of further messages."
    )
    assert strip_quoted(reply) == "Sounds good, tell me more"
    assert classify(reply) == "positive"


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("Can we stop by your booth?", "question"),
        ("Don't stop now, this is great", "other"),
        ("Stop emailing me", "opt_out"),
        ("stop.", "opt_out"),
    ],
)
def test_bare_stop_only_on_its_own(text: str, intent: str) -> None:
    assert classify(text) == intent
