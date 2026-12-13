"""Versioned prototype rate card (FR-BILL-003). A version is never edited: change prices by adding
a new version. Amounts are in minor units (paise). Local providers cost nothing to run; the
customer charge is the prototype price used to show what a plan would bill."""

RATE_CARD_VERSION = "prototype-2026.12"
CURRENCY = "INR"

# feature -> (unit, estimated provider cost per unit, customer charge per unit), minor units
RATES: dict[str, tuple[str, int, int]] = {
    "demo.session": ("session", 0, 5000),
    "meeting.participant_minutes": ("minute", 0, 100),
    "ai.answer": ("answer", 0, 200),
    "browser.action": ("action", 0, 50),
}


def price(feature: str, quantity: int) -> tuple[int, int]:
    if feature not in RATES:
        raise ValueError(f"unknown usage feature: {feature}")
    _unit, cost, charge = RATES[feature]
    return cost * quantity, charge * quantity
