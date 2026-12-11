"""Shared field validators."""

from typing import Annotated

from email_validator import EmailNotValidError, validate_email
from pydantic import AfterValidator, BeforeValidator


def _email(value: str) -> str:
    try:
        # test_environment allows reserved domains such as example.test for synthetic data.
        result = validate_email(value, check_deliverability=False, test_environment=True)
    except EmailNotValidError as exc:
        raise ValueError("Enter a valid email address.") from exc
    return result.normalized.lower()


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


Email = Annotated[str, BeforeValidator(_strip), AfterValidator(_email)]


def _timezone(value: str) -> str:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

    if value not in available_timezones():
        raise ValueError("Enter a valid IANA timezone, e.g. Asia/Kolkata.")
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:  # pragma: no cover - guarded above
        raise ValueError("Enter a valid IANA timezone, e.g. Asia/Kolkata.") from exc
    return value


def _country(value: str) -> str:
    import re

    if not re.fullmatch(r"[A-Z]{2}", value):
        raise ValueError("Use a two-letter uppercase ISO 3166-1 country code, e.g. IN.")
    return value


Timezone = Annotated[str, BeforeValidator(_strip), AfterValidator(_timezone)]
CountryCode = Annotated[str, BeforeValidator(_strip), AfterValidator(_country)]


def _website(value: str) -> str:
    from urllib.parse import urlsplit

    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname or " " in value:
        raise ValueError("Enter a full http(s) URL, e.g. https://example.com.")
    return value


WebsiteUrl = Annotated[str, BeforeValidator(_strip), AfterValidator(_website)]


def _currency(value: str) -> str:
    import re

    if not re.fullmatch(r"[A-Z]{3}", value):
        raise ValueError("Use a three-letter uppercase ISO 4217 currency code, e.g. INR.")
    return value


CurrencyCode = Annotated[str, BeforeValidator(_strip), AfterValidator(_currency)]
