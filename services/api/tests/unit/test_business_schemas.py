"""FR-BIZ-001: business profile field validation."""

import pytest
from pydantic import ValidationError

from app.modules.businesses.schemas import BusinessCreate

VALID = {
    "display_name": "Northstar Flow",
    "industry": "SaaS",
    "country": "IN",
    "timezone": "Asia/Kolkata",
}


def _fields(exc: pytest.ExceptionInfo[ValidationError]) -> set[str]:
    return {str(e["loc"][0]) for e in exc.value.errors()}


def test_accepts_valid_profile() -> None:
    b = BusinessCreate(**VALID, website="https://northstar.example", sender_email="hi@n.example")
    assert b.language == "en" and b.status == "draft"


@pytest.mark.parametrize("tz", ["Mars/Base", "", "UTC+5"])
def test_rejects_bad_timezone(tz: str) -> None:
    with pytest.raises(ValidationError) as exc:
        BusinessCreate(**{**VALID, "timezone": tz})
    assert _fields(exc) == {"timezone"}


@pytest.mark.parametrize("country", ["in", "IND", "I"])
def test_rejects_bad_country(country: str) -> None:
    with pytest.raises(ValidationError) as exc:
        BusinessCreate(**{**VALID, "country": country})
    assert _fields(exc) == {"country"}


@pytest.mark.parametrize("url", ["javascript:alert(1)", "ftp://x.example", "not a url", "https://"])
def test_rejects_bad_website(url: str) -> None:
    with pytest.raises(ValidationError) as exc:
        BusinessCreate(**{**VALID, "website": url})
    assert _fields(exc) == {"website"}


def test_requires_core_fields() -> None:
    with pytest.raises(ValidationError) as exc:
        BusinessCreate()  # type: ignore[call-arg]
    assert _fields(exc) == {"display_name", "industry", "country", "timezone"}


def test_rejects_bad_status_and_language() -> None:
    with pytest.raises(ValidationError) as exc:
        BusinessCreate(**VALID, status="live", language="English")
    assert _fields(exc) == {"status", "language"}
