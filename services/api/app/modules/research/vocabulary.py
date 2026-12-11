"""The closed fact vocabulary shared by research and qualification (FR-LEAD-008/009).

Only these keys can ever be stored as research facts or referenced by an ICP rule. Personal
identifiers and sensitive characteristics are deliberately absent: they cannot reach the score.
"""

import re
from typing import Any

FACT_KEYS: frozenset[str] = frozenset(
    {
        "industry",
        "employee_count",
        "country",
        "company_domain",
        "job_title",
        "stated_need",
        "timing_signal",
        "budget_signal",
    }
)

# Named so an ICP that tries to use one gets a specific refusal, not a generic "unknown field".
SENSITIVE_FIELDS: frozenset[str] = frozenset(
    {
        "age",
        "date_of_birth",
        "gender",
        "sex",
        "religion",
        "caste",
        "ethnicity",
        "race",
        "nationality",
        "health",
        "disability",
        "sexual_orientation",
        "marital_status",
        "pregnancy",
        "political_opinion",
        "union_membership",
        "biometric",
    }
)

BUDGET_SIGNALS: tuple[str, ...] = ("confirmed", "likely", "none")
MAX_TEXT = 500
_COUNTRY = re.compile(r"^[A-Z]{2}$")


def coerce(key: str, value: Any) -> Any:
    """Return the value in its canonical type for `key`, or raise ValueError."""
    if key not in FACT_KEYS:
        raise ValueError(f"fact key not allowed: {key}")
    if key == "employee_count":
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("employee_count must be a non-negative integer")
        return value
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be non-empty text")
    text = " ".join(value.split())
    if len(text) > MAX_TEXT:
        raise ValueError(f"{key} is too long")
    if key == "country":
        text = text.upper()
        if not _COUNTRY.match(text):
            raise ValueError("country must be an ISO-2 code")
    if key == "budget_signal":
        text = text.lower()
        if text not in BUDGET_SIGNALS:
            raise ValueError("budget_signal must be confirmed, likely or none")
    if key == "company_domain":
        text = text.lower()
    return text
